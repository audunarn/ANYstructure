"""What the installed ANYbuckling can do, and how ANYstructure shows the confidence of its usage factors.

Nothing here changes a usage factor or a pass/fail decision.
"""
import contextlib
import copy
import functools
import gc
import math
import threading
import tkinter as tk

import anybuckling.helpers as _helpers

try:
    from anystruct import line_structure, project_services
    from anystruct.semianalytical_design import has_lateral_pressure, usage, with_design_yield
except ModuleNotFoundError:
    from ANYstructure.anystruct import line_structure, project_services
    from ANYstructure.anystruct.semianalytical_design import has_lateral_pressure, usage, with_design_yield

# -- beta in the torsional buckling strength of stiffeners, DNV-RP-C201 sec. 7.5.2 ----------------------------------
BETA_KEY = 'torsional buckling beta'
BETA_SUPPORTED = hasattr(_helpers, 'TORSIONAL_BUCKLING_BETA')
# An ANYbuckling without the choice always calculates with eq. (7.35).
_STOCKY = 'eq. 7.35 (stocky plates)'
BETA_CHOICES = tuple(getattr(_helpers, 'TORSIONAL_BUCKLING_BETA', (_STOCKY,)))
BETA_DEFAULT = '1.0' if BETA_SUPPORTED else _STOCKY
BETA_UNSUPPORTED_REASON = ('The installed ANYbuckling has no choice of torsional beta and always calculates with '
                           'eq. 7.35. A newer ANYbuckling is needed; a choice saved in a project is not kept.')


def beta_used_text(buckling_results):
    """The beta a prescriptive result was calculated with."""
    local = buckling_results.get('Local buckling')
    used = local.get('Torsional buckling beta') if isinstance(local, dict) else None
    if used is not None:
        return str(used)
    return 'not reported' if BETA_SUPPORTED else 'eq. 7.35 (fixed by the installed ANYbuckling)'


def with_own_beta(shared_main_dict, own_main_dict):
    """The settings of another line with this line's own torsional beta."""
    main_dict = dict(shared_main_dict)
    main_dict[BETA_KEY] = list(own_main_dict.get(BETA_KEY, ['1.0', '']))
    return main_dict


# -- prescriptive RP-C201 usage factors -----------------------------------------------------------------------------
_PRESCRIPTIVE_USAGE = {
    'Plate': ('Plate buckling',),
    'Stiffener': ('Overpressure plate side', 'Overpressure stiffener side', 'Resistance between stiffeners',
                  'Shear capacity'),
    'Girder': ('Overpressure plate side', 'Overpressure girder side', 'Shear capacity'),
}
# The plate yield check at a sniped stiffener end (ANYbuckling 'Sniped end plate yield'). True: it counts as a usage
# factor in the report, window, FE and optimiser. False: it is only shown in the result view.
SNIPED_END_YIELD_GOVERNS = True
_SNIPED = ('Local buckling', 'Sniped end plate yield')
# Dimensions in mm and texts, not usage factors.
_NOT_USAGE = {('Local buckling', 'Stiffener'), ('Local buckling', 'Girder'),
              ('Local buckling', 'Torsional buckling beta'), _SNIPED}


def _holds_a_number(value):
    if isinstance(value, dict):
        return any(map(_holds_a_number, value.values()))
    if isinstance(value, (list, tuple)):
        return any(map(_holds_a_number, value))
    return not isinstance(value, (str, bool, type(None)))


def checked_prescriptive(buckling):
    """
    A prescriptive result in which every usage factor that is expected but missing, None, NaN or -infinity is
    +infinity: it fails, is shown as such and hides no other value. Every consumer reads the factors through this.
    """
    checked = dict(buckling)
    for group, names in _PRESCRIPTIVE_USAGE.items():
        entries = checked.get(group)
        entries = dict(entries) if isinstance(entries, dict) else {}
        # Without a girder ANYbuckling gives zeros; a group of only zeros is not an incomplete one.
        if group == 'Girder' and entries and all(value == 0 for value in entries.values()):
            names = ()
        checked[group] = {**entries, **{name: usage(entries.get(name)) for name in names}}
    local = checked.get(_SNIPED[0])
    if isinstance(local, dict) and _SNIPED[1] in local:  # only there with a sniped end
        checked[_SNIPED[0]] = {**local, _SNIPED[1]: usage(local[_SNIPED[1]])}
    return checked


def is_prescriptive(result):
    """True for a prescriptive RP-C201 result, also an incomplete one."""
    return _SNIPED[0] in result or any(
        isinstance(result.get(group), dict) and set(names) & set(result[group])
        for group, names in _PRESCRIPTIVE_USAGE.items())


def prescriptive_usage_factors(buckling):
    """[((group, name), usage factor)] of a prescriptive result. An unknown numeric entry raises ValueError.

    Without any of the groups of usage factors there is no result and the list is empty.
    """
    if any(group in buckling for group in _PRESCRIPTIVE_USAGE):
        buckling = checked_prescriptive(buckling)
    factors = []
    for group, entries in buckling.items():
        if not isinstance(entries, dict):
            if group == 'Local buckling' and entries == 0:  # optimising runs
                continue
            entries = {'': entries}
        for name, value in entries.items():
            governing_sniped = SNIPED_END_YIELD_GOVERNS and (group, name) == _SNIPED
            if name in _PRESCRIPTIVE_USAGE.get(group, ()) or governing_sniped:
                factors.append(((group, name), usage(value)))
            elif (group, name) not in _NOT_USAGE and _holds_a_number(value):
                raise ValueError(f"Unknown entry '{group}' / '{name}' in the buckling result: not known whether it "
                                 "is a usage factor.")
    return factors


def solver_has_design_yield(solver):
    """True when the solver's optimisation vectors already are the fy / gamma_M check under pressure."""
    return hasattr(solver, '_design_yield_usage')


# -- confidence of the semi-analytical usage factors ----------------------------------------------------------------
WIDER_THAN_LONG = 'stiffened-panel-wider-than-long:first-yield-may-be-far-unconservative'
_PLAIN = {
    WIDER_THAN_LONG:
        'Panel is wider than long (span shorter than stiffener spacing): the real usage factor can be MUCH HIGHER '
        'than shown. Found so far: about 1 % at length/spacing 0.5, 3 to 6 % at 0.4, 10 to 32 % at 0.2.',
    'very-slender-plate:first-yield-up-to-3-percent-unconservative-at-usage-factors-up-to-2':
        'Very slender plate: the usage factor can be up to 3 % too low (for usage factors up to 2).',
    'pressure-above-measured-range:first-yield-accuracy-not-verified':
        'Lateral pressure above the range the method has been checked for: accuracy not verified.',
    'ultimate-capped-at-global-column-elastic-factor':
        'The ultimate capacity is limited to the elastic global column buckling load.',
    'ultimate-close-to-global-column-elastic-factor':
        'The ultimate capacity is close to the elastic global column buckling load.',
    'continuation-lost-stability': 'The load path lost stability during the calculation.',
    'usage-order:ultimate-exceeds-buckling':
        'The ultimate usage factor is above the buckling usage factor, which should not happen.',
    'mode-convergence:non-valid-refined-basis': 'The check with a finer solution basis did not give a result.',
    'mode-convergence:unavailable': 'The effect of a finer solution basis is unknown.',
    'axial-stress-envelope:unequal-ends':
        'Unequal axial end stresses: both ends are solved and the larger usage factor is shown.',
    'aspect ratio': 'Panel length / width is outside the covered range.',
    'slenderness': 'Plate slenderness is outside the covered range.',
    'web-flange-ratio': 'Stiffener web or flange proportions are outside the covered range.',
}
_END_LABELS = ('compression-end', 'tension-end', 'more-compressed-end', 'less-compressed-end', 'single')
_DRIFT = 'mode-convergence:max-drift='
# True for every panel in ANYstructure, which never runs that check; shown, it would hide the real reason.
_NOT_SHOWN = 'mode-convergence:not-run'


def _code(reason):
    """The reason without the labels the solver puts in front of it."""
    text = str(reason)
    for label in _END_LABELS + ('downgrade', 'domain'):
        if text.startswith(label + ':'):
            text = text[len(label) + 1:]
    return text


def plain_reason(reason):
    """The reason in plain words. An unknown reason is returned as it is."""
    code = _code(reason)
    if code.startswith(_DRIFT):
        try:
            drift = float(code[len(_DRIFT):])
        except ValueError:
            return str(reason)
        return f'With a finer solution basis the result changes by up to {100 * drift:.3g} %.'
    return _PLAIN.get(code, str(reason))


def plain_reasons(reasons):
    """Plain texts without repeats, the panel-wider-than-long warning first."""
    shown = [reason for reason in reasons if _code(reason) != _NOT_SHOWN]
    ordered = sorted(shown, key=lambda reason: _code(reason) != WIDER_THAN_LONG)
    return list(dict.fromkeys(plain_reason(reason) for reason in ordered))


def confidence_lines(low, reasons, prefix=''):
    """Lines to show next to a usage factor; none unless the confidence is low."""
    if not low:
        return []
    texts = plain_reasons(reasons) or ['The solver gave no reason.']
    return [f'{prefix}LOW CONFIDENCE in the SemiAnalytical usage factor:'] + ['- ' + text for text in texts]


def shown_color(color, low):
    """A low-confidence pass must not look like an ordinary pass. Stored colours and decisions are not changed."""
    return 'orange' if low and color == 'green' else color


def marked_uf(text, color, low, uf=None, separator=' '):
    """(label, colour) of a shown usage factor: every label and colour of a SemiAnalytical result goes through here.

    Without uf, the colour 'green' tells that the factor passes.
    """
    if not low:
        return text, color
    passes = color == 'green' if uf is None else uf <= 1
    return text + separator + 'LOW CONFIDENCE', 'orange' if passes else color


def combine_confidence(solves):
    """(low, reasons) of several solver result dictionaries: low if any of them is."""
    low = [solved for solved in solves if solved.get('confidence') == 'low']
    return bool(low), list(dict.fromkeys(reason for solved in low for reason in solved.get('confidence_reasons') or []))


def panel_low_confidence(solver, structure, lat_press):
    """(low, reasons) of one AllStructure, lat_press in kPa. With pressure also the fy / gamma_M solve counts."""
    try:
        solves = [solver.solve_anystructure_panel(structure, lat_press)]
        material_factor = float(structure.Plate.mat_factor)
        if material_factor != 1 and has_lateral_pressure(structure, lat_press):
            solves.append(solver.solve_anystructure_panel(
                with_design_yield(structure, material_factor), lat_press))
    except Exception as err:
        return True, [f'The confidence could not be determined: {err}']
    return combine_confidence(solves)


def optimised_panels_text(solver, panels):
    """Warning text for [(name, structure, lat_press in kPa or None)]; empty if none has low confidence."""
    lines = []
    for name, structure, lat_press in panels:
        if lat_press is None:
            lines.append(f'{name}Confidence not checked: the design pressure of this panel is not stored.')
            continue
        lines += confidence_lines(*panel_low_confidence(solver, structure, lat_press), prefix=name)
    return '\n'.join(lines)


def not_checked_lines(panels):
    """Warning lines for [(name, chosen structure)]: the chosen checks that the optimiser did not run."""
    return [name + text for name, structure in panels for _, text in getattr(structure, 'not_checked', ())]


def girder_note(structure_has_girder, method):
    """Warning that the girder itself is not covered by the chosen method; None if it is, or there is no girder."""
    if structure_has_girder and str(method).startswith(('SemiAnalytical', 'ML-')):
        return f'Girder NOT checked: {method} does not cover girders. DNV-RP-C201 - prescriptive covers it.'
    return None


def return_changes(accepted, line, pressure=None, line_pressure=None):
    """Warning lines on what returning an accepted panel to its line changes, or does not change.

    The pressures are in MPa: the one of the accepted panel and the one of the line's loads.
    """
    lines = []
    if accepted.Plate.mat_factor != line.Plate.mat_factor:
        lines.append(f'Return changes the material factor of the line from {line.Plate.mat_factor:g} to '
                     f'{accepted.Plate.mat_factor:g}.')
    side, own_side = (getattr(panel, '_overpressure_side', None) for panel in (accepted, line))
    if side != own_side:
        lines.append(f'Return changes the pressure side of the line from {own_side} to {side}.')
    if pressure is not None and not math.isclose(pressure, line_pressure, rel_tol=1e-9, abs_tol=1e-12):
        lines.append(f'Optimised for {pressure * 1000:g} kPa. Return does not change the loads: the line has '
                     f'{line_pressure * 1000:g} kPa.')
    return lines


def usage_text(value, passes):
    """A usage factor of the constraint checks. A check that gives none has None, also when it passes."""
    if value is None:
        return 'it passes' if passes else 'not available'
    return f'{value:.3f}'


# Set on the structure objects by the check itself; not input.
_SET_BY_THE_CHECK = frozenset(('lat_press', '_lat_press', 'need_recalc', '_need_recalc'))


def _plain(value, seen=()):
    """Comparable form of anything stored with a line: every attribute of every object, so none has to be listed."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if hasattr(value, 'tolist'):  # numpy
        return _plain(value.tolist(), seen)
    if isinstance(value, tk.Variable):
        return _plain(value.get(), seen)
    if id(value) in seen:
        return 'seen'
    seen = seen + (id(value),)
    if isinstance(value, (list, tuple)):
        return [_plain(item, seen) for item in value]
    if not isinstance(value, dict):
        if not hasattr(value, '__dict__'):
            return type(value).__name__
        value = dict(vars(value), __class__=type(value).__name__)
    return [(name, _plain(value[key], seen)) for name, key in sorted((str(key), key) for key in value)
            if name not in _SET_BY_THE_CHECK]


def same_state(first, second):
    """Two states of line_state: numbers within 1e-9 relative (absolute if one is zero), everything else exactly."""
    if type(first) is not type(second):
        return False
    if isinstance(first, (list, tuple)):
        return len(first) == len(second) and all(same_state(a, b) for a, b in zip(first, second))
    if isinstance(first, float):
        if math.isnan(first) or math.isnan(second):
            return math.isnan(first) and math.isnan(second)
        if first == 0 or second == 0:
            return abs(first - second) <= 1e-9
        return math.isclose(first, second, rel_tol=1e-9)
    return first == second


def line_state(app, line):
    """
    Everything the check of a line depends on, as the main window reads it: what is stored with the line (structure,
    fatigue data, loads, load combinations, cylinder), its load factors, the tanks beside it, its position, the
    accelerations, and the pressures calculated from these. None without the line.
    """
    bundle = app._line_to_struc.get(line)
    if bundle is None:
        return None

    def read(function, *args):
        try:
            return function(*args)
        except (KeyError, AttributeError) as err:  # nothing there to read, as for the check itself
            return type(err).__name__

    def pressure_input():
        given = app._build_line_pressure_input(line)
        return [given.coordinate, given.defined_tanks, given.accelerations,
                project_services.LinePressureService.calculate_combinations(given, get_load_info=True)]

    fatigue = line_structure.fatigue(bundle)
    return _plain([
        bundle,
        {key: value for key, value in app._new_load_comb_dict.items() if key[1] == line},
        read(app.get_highest_pressure, line),
        read(pressure_input),
        None if fatigue is None else read(lambda: app.get_fatigue_pressures(line, fatigue.get_accelerations())),
    ])


def may_install(app, made_for, active_line=None):
    """
    Return installs a result only in the line it was made for, and only if that line is as it was then.
    made_for is [(line, line_state)]; active_line is the selected line, for a window that returns to that one.
    Says why not and gives False otherwise.
    """
    from tkinter import messagebox
    reasons = []
    for line, state in made_for:
        if active_line is not None and active_line != line:
            reasons.append(f'The result is for {line}, but the active line is {active_line or "none"}.')
        elif line not in app._line_to_struc:
            reasons.append(f'{line} no longer has a structure.')
        elif state is None or not same_state(line_state(app, line), state):
            reasons.append(f'{line} or its loads have changed since the result was made.')
    if reasons:
        messagebox.showinfo(title='Nothing to return', message='Nothing is installed.\n' + '\n'.join(reasons))
    return not reasons


def modal_child(child, owner):
    """Give a child window of an optimiser window the input, and give it back however the child is closed."""
    def restore(event):
        if event.widget is child:
            try:
                if str(owner.tk.call('grab', 'current', '.')) in ('', str(child)):  # else a running search has it
                    owner.grab_set()
            except tk.TclError:
                pass  # the optimiser window is closing too

    child.bind('<Destroy>', restore, add='+')
    child.grab_set()


def run_in_background(widget, work, done, poll_ms=100):
    """Run work() in a thread and give its result to done() in the GUI thread of widget."""
    outcome = []

    def target():
        try:
            outcome.append(work())
        except BaseException as err:  # also SystemExit and the like: the window must say so
            outcome.append(f'The confidence of the result could not be checked: {type(err).__name__}: {err}')

    gc.collect()  # so that dead Tk objects are not finalised in the worker thread
    thread = threading.Thread(target=target, daemon=True)
    thread.start()

    def poll():
        if thread.is_alive():
            widget.after(poll_ms, poll)
        else:
            done(outcome[0])

    widget.after(poll_ms, poll)
    return thread


def show_optimised_confidence(window, solver, panels, not_checked='', **place):
    """Show next to an optimisation result which of the chosen panels have a low-confidence usage factor.

    not_checked is a text on checks that were not run; it is shown at once and stays.
    window is the optimiser window; place are the arguments of the label's place(). The panels are solved in a
    background thread. A new call, also with no panels, replaces what an earlier one shows.
    """
    import tkinter as tk
    label = getattr(window, '_confidence_label', None)
    if label is None:
        label = window._confidence_label = tk.Label(window._frame, justify=tk.LEFT, anchor='w', wraplength=760,
                                                    font='Verdana 9 bold', fg='darkorange3', bg='lightyellow')
    token = window._confidence_token = getattr(window, '_confidence_token', 0) + 1
    label.place_forget()
    if not panels and not not_checked:
        return None

    def show(text):
        if token != window._confidence_token:
            return
        text = '\n'.join(part for part in (not_checked, text) if part)
        label.config(text=text)
        if text:
            label.place(**place)
            label.lift()
        else:
            label.place_forget()

    if not panels:
        show('')
        return None
    show('Checking the confidence of the chosen panel(s) ...')
    return run_in_background(window._frame, lambda: optimised_panels_text(solver, panels), show)


class WindowClosed(Exception):
    """The window of a running search has been closed: it stops, and there is nothing to show."""


def solve_unless_closed(window, solve, *args, **kwargs):
    """
    solve(*args, **kwargs) for a search of an optimiser window. A close that was clicked takes effect before the
    solve, or straight after it, and ends the search (see one_search): no further solve, nothing drawn or asked.
    """
    def stop_if_closed():
        frame = getattr(window, '_frame', None)
        if frame is None:
            return
        try:
            frame.update()  # a close clicked meanwhile is handled here; the buttons are disabled
            open_still = frame.winfo_exists()
        except tk.TclError:  # the whole application is gone
            open_still = False
        if not open_still:
            raise WindowClosed

    stop_if_closed()
    result = solve(*args, **kwargs)
    stop_if_closed()
    return result


def _is_closed(window):
    frame = getattr(window, '_frame', None)
    try:
        return frame is not None and not frame.winfo_exists()
    except tk.TclError:
        return True


@contextlib.contextmanager
def input_held(window):
    """
    While a search runs, no mouse or key input reaches any window of the application: the grab and the focus are on the
    disabled Run button, which answers to nothing. Events are handled between the solves so that a close of the window
    ends the search; the close box does not depend on the grab. Afterwards the earlier grab and focus are back.
    Tk's mouse wheel does not heed a grab, so its bindings, of widgets and of their classes, are taken away meanwhile.
    """
    holder = getattr(window, 'run_button', None)
    if holder is None:
        yield
        return
    name, call, bindtags = str(holder), holder.tk.call, holder.bindtags()
    grab = str(call('grab', 'current', '.'))
    focus = str(call('focus')) or str(call('focus', '-lastfor', name))
    widgets = ['.']
    for path in widgets:  # grows
        widgets.extend(holder.tk.splitlist(call('winfo', 'children', path)))
    tags = {'all', *widgets, *(call('winfo', 'class', path) for path in widgets)}
    wheel = {tag: script for tag in tags if (script := call('bind', tag, '<MouseWheel>'))}
    try:
        with contextlib.suppress(tk.TclError):  # not viewable: then nothing can be clicked either
            call('grab', 'set', name)
        call('focus', name)
        holder.bindtags(('input held',))  # has no bindings
        for tag in wheel:
            call('bind', tag, '<MouseWheel>', '')
        yield
    finally:
        try:
            for tag, script in wheel.items():
                if not str(tag).startswith('.') or call('winfo', 'exists', tag):
                    call('bind', tag, '<MouseWheel>', script)
            if call('winfo', 'exists', name):
                holder.bindtags(bindtags)
                call('grab', 'release', name)
            # What the search opened keeps the grab and the focus if it took them.
            if str(call('focus')) in ('', name) and call('winfo', 'exists', focus):
                call('focus', focus)
            if not str(call('grab', 'current', '.')) and call('winfo', 'exists', grab):
                call('grab', 'set', grab)
        except tk.TclError:
            pass  # the application was closed


def cancel_callbacks_on_close(frame):
    """When the window closes, its callbacks that are still queued (after) are cancelled."""
    def cancel(event):
        if event.widget is not frame:
            return
        own = set(getattr(frame, '_tclCommands', None) or ())
        for identifier in frame.tk.splitlist(frame.tk.call('after', 'info')):
            script = frame.tk.splitlist(frame.tk.call('after', 'info', identifier))[0]
            if str(script) in own:
                frame.after_cancel(identifier)

    frame.bind('<Destroy>', cancel, add='+')


# The buckling checks of an optimiser window by their place in const_chk, with the names of the main window.
BUCKLING_CHECKS = {3: 'DNV-RP-C201 - prescriptive', 7: 'SemiAnalytical S3/U3', 9: 'ML-Numeric (PULS based)'}


def main_window_choice(app):
    """(material factor, method) as chosen in the main window."""
    return float(app._new_material_factor.get()), app._new_buckling_method.get()


def main_window_usage(app, line, accepted):
    """
    The buckling usage factor the main window would show for the accepted panel on the line with its present material
    factor and method; None if it shows none.
    """
    bundle = app._line_to_struc[line]
    factor, method = main_window_choice(app)
    panel = copy.deepcopy(accepted)
    for part in (panel.Plate, panel.Stiffener, panel.Girder):
        if part is not None:
            part.mat_factor = factor
    panel.need_recalc = True
    own, logged = bundle[0], app._state_logger.get(line)
    bundle[0] = panel
    try:
        state = app.get_color_and_calc_state(current_line=line, active_line_only=True)
        valid = {'SemiAnalytical S3/U3': 'SemiAnalytical valid',
                 'ML-Numeric (PULS based)': 'ML buckling numeric valid'}.get(method)
        if valid is not None and state[valid][line].get('valid prediction') != 1:
            return None
        return state['utilization'][line]['active buckling']
    except Exception:  # the question says that there is none
        return None
    finally:
        bundle[0] = own
        if logged is None:
            app._state_logger.pop(line, None)
        else:
            app._state_logger[line] = logged


def accepts_present_choice(app, accepted, searched_with, parent):
    """
    accepted is {line: panel} and searched_with {line: (the main window's choice at the start, the checks of the
    search)}. If the main window has been given another choice since, the user is told what the search checked and the
    usage factor by the present choice, and chooses whether to install.
    """
    from tkinter import messagebox
    present = main_window_choice(app)
    rows = []
    for line, panel in accepted.items():
        choice, checks = searched_with[line]
        factor = panel.Plate.mat_factor
        methods = [method for index, method in BUCKLING_CHECKS.items() if checks[index]]
        if same_state(_plain(choice), _plain(present)) or (
                same_state(factor, present[0]) and present[1] in methods):  # what the search checked
            continue
        usage_factor = usage_text(main_window_usage(app, line, panel), False)
        searched = 'method ' + ' and '.join(f'"{method}"' for method in methods) if methods else 'no buckling check'
        rows.append(f'{line} was searched with material factor {factor:g} and {searched}: usage factor '
                    f'{usage_factor} by the present choice.')
    if not rows:
        return True
    return messagebox.askyesno(
        title='Another choice in the main window',
        message=f'The main window now has material factor {present[0]:g} and method "{present[1]}".\n\n'
                + '\n'.join(rows) + '\n\nReturn installs the panel(s) with the material factor of the search.'
                                     '\n\nInstall anyway?',
        parent=parent)


_searching_windows = []  # the optimiser windows whose search is running
_estimate_wanted = set()  # windows whose running-time estimate waits until no search runs


def estimate_after_search(update):
    """
    For update_running_time of the optimiser windows. It clears buckling ticks and can show a message box, so while a
    search of any of these windows runs it only remembers that it is wanted (see one_search).
    """
    @functools.wraps(update)
    def run(window, *args):
        if _searching_windows:
            window._running_time_after_id = None
            _estimate_wanted.add(window)
            return None
        return update(window, *args)
    return run


def _hold_estimate(window):
    """Cancel the estimate that window has queued, and remember that it is wanted."""
    pending = getattr(window, '_running_time_after_id', None)
    if pending is not None:
        with contextlib.suppress(tk.TclError):
            window._frame.after_cancel(pending)
        window._running_time_after_id = None
        _estimate_wanted.add(window)


def _schedule_held_estimates():
    wanted = list(_estimate_wanted)
    _estimate_wanted.clear()
    for window in wanted:
        if not _is_closed(window):
            window.schedule_running_time_update()


def one_search(method):
    """
    For the searches of the optimiser windows. While one runs, no window takes input (input_held), the buttons are
    disabled and a second search or a Return is refused (window._searching); a search that stops with an error leaves
    no result.
    However it ends, the Run button gets back its text and state, and after an error also its colours.
    """
    @functools.wraps(method)
    def run(window, *args, **kwargs):
        if getattr(window, '_searching', False):
            return None
        buttons = [button for button in (getattr(window, name, None) for name in (
            'run_button', 'close_and_save', 'cost_study_button', 'weight_weld_study_button', '_toggle_btn'))
                   if button is not None]
        states = [button.cget('state') for button in buttons]
        run_button = getattr(window, 'run_button', None)
        look = {} if run_button is None else {name: run_button.cget(name) for name in ('text', 'relief', 'bg', 'fg')}
        window._searching = True
        failed = False
        with input_held(window):
            try:
                _searching_windows.append(window)
                _hold_estimate(window)
                for button in buttons:
                    button.config(state='disabled')
                return method(window, *args, **kwargs)
            except BaseException as error:
                if isinstance(error, WindowClosed) or (isinstance(error, Exception) and _is_closed(window)):
                    return None  # stopped by closing the window; the error is that of its widgets being gone
                failed = True
                if hasattr(window, '_opt_results'):
                    window._opt_results = type(window._opt_results)()
                    window._opt_runned = False  # nothing to draw
                if hasattr(window, '_geo_results'):
                    window._geo_results = None
                raise
            finally:
                try:
                    frame = getattr(window, '_frame', None)
                    if frame is not None:
                        frame.update()  # input given during the search goes nowhere
                    for button, state in zip(buttons, states):
                        button.config(state=state)
                    if failed and hasattr(window, '_opt_actual_running_time'):
                        window._opt_actual_running_time.config(text='The run failed.')
                    if look:
                        run_button.config(**(look if failed else {name: look[name] for name in ('text', 'relief')}))
                except tk.TclError:
                    pass  # the window was closed
                finally:
                    window._searching = False
                    if window in _searching_windows:
                        _searching_windows.remove(window)
                    if not _searching_windows:
                        _schedule_held_estimates()
    return run


def errors_shown(title):
    """
    For the buttons of the optimiser windows: an error, also one raised in a worker process, is shown to the user.
    Tk would only print it, which is not visible without a console.
    """
    def decorate(method):
        @functools.wraps(method)
        def run(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except Exception as err:
                from tkinter import messagebox
                messagebox.showerror(title=title, message=f'{type(err).__name__}: {err}')
                raise
        return run
    return decorate
