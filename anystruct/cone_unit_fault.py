'''
Cones saved before bending and torsion were converted in the right unit (see helper_cylinder_stress_to_force_to_stress)
hold forces and stresses that differ by 1000. Either side may be the one the user entered, and the file does not say
which, so nothing is changed until the user has chosen.

The functions read the property dictionaries of a cylinder: 'Main class' (stresses in Pa, forces in kNm) and 'Shell'
(m, deg), as saved and as the object returns them.
'''
import math
import warnings

NOTE = 'saved with a unit fault, choose the right loads'
_FAULT = 1000.0  # the force-derived stress divided by the stored one


class ConeUnitFaultWarning(UserWarning):
    pass


def _value(properties, key):
    value = properties.get(key, [None])[0]
    return 0.0 if value is None else float(value)


def _from_forces(main, shell):
    '''(bending, torsion) stresses [Pa] of the stored forces at the small end; None if this is no complete cone.'''
    if main.get('geometry', [None])[0] != 9:
        return None
    r1, r2, thk = (_value(shell, key) for key in ('cone r1', 'cone r2', 'plate_thk'))
    r, te = min(r1, r2), thk * math.cos(math.radians(_value(shell, 'cone alpha')))
    if not (r > 0 and te > 0):
        return None
    return (math.hypot(_value(main, 'cone M1sd'), _value(main, 'cone M2sd')) * 1000 / (math.pi * r ** 2 * te),
            abs(_value(main, 'cone Tsd')) * 1000 / (2 * math.pi * r ** 2 * te))


def _old_fault(converted, stored):
    return converted != 0 and stored != 0 and math.isclose(converted / abs(stored), _FAULT, rel_tol=1e-3)


def has_fault(main, shell):
    converted = _from_forces(main, shell)
    return converted is not None and any(_old_fault(value, _value(main, key))
                                         for value, key in zip(converted, ('smsd', 'tTsd')))


def cylinder_has_fault(cylinder):
    return cylinder is not None and cylinder.geometry == 9 and \
        has_fault(cylinder.get_main_properties(), cylinder.ShellObj.get_main_properties())


def from_inputs(r1, r2, length, thk, smsd, tTsd, M1sd, M2sd, Tsd):
    '''(main, shell) as above from input fields: geometry in mm, stresses in MPa, forces in kNm.'''
    main = {'geometry': [9], 'smsd': [smsd * 1e6], 'tTsd': [tTsd * 1e6], 'cone M1sd': [M1sd], 'cone M2sd': [M2sd],
            'cone Tsd': [Tsd]}
    shell = {'cone r1': [r1 / 1000], 'cone r2': [r2 / 1000], 'plate_thk': [thk / 1000],
             'cone alpha': [math.degrees(math.atan(abs(r2 - r1) / length)) if length else 0]}
    return main, shell


def chosen(main, shell, choice):
    '''The values that make the pair consistent; choice is 'forces' or 'stresses', the side that is right.'''
    converted = _from_forces(main, shell)
    if choice == 'forces':
        return {'smsd': converted[0], 'tTsd': converted[1]}
    result = {}
    for value, stress, forces in zip(converted, ('smsd', 'tTsd'), (('cone M1sd', 'cone M2sd'), ('cone Tsd',))):
        if value != 0 and _value(main, stress) != 0:
            result.update({key: _value(main, key) * abs(_value(main, stress)) / value for key in forces})
    return result


def settle_cylinder(cylinder, choice):
    values = chosen(cylinder.get_main_properties(), cylinder.ShellObj.get_main_properties(), choice)
    for key, value in values.items():
        # ANYbuckling has no setter for the cone forces.
        setattr(cylinder, '_' + key.replace(' ', '_') if key.startswith('cone') else key, value)


def readings(main, shell):
    '''Both readings of a faulty pair, as text.'''
    def text(choice):
        values = dict(main, **{key: [value] for key, value in chosen(main, shell, choice).items()})
        return 'M1 = %.6g, M2 = %.6g, T = %.6g kNm, bending %.6g, torsion %.6g MPa' % (
            _value(values, 'cone M1sd'), _value(values, 'cone M2sd'), _value(values, 'cone Tsd'),
            _value(values, 'smsd') / 1e6, abs(_value(values, 'tTsd')) / 1e6)

    return '  as forces: ' + text('forces') + '\n  as stresses: ' + text('stresses')


def message(cylinders):
    '''The text for [(line name, main, shell)] of faulty cones.'''
    return 'Bending and torsion of these conical shells were saved with a unit fault: forces and stresses differ ' \
           'by 1000.\n\n' + '\n'.join(name + ':\n' + readings(main, shell) for name, main, shell in cylinders) + \
           '\n\nNothing is changed yet. You must choose which side is right: the question comes when the loads of ' \
           'the line are used (add structure, optimiser Return). Until then the usage factor uses the forces.'


def ask(name, main, shell):
    '''The user's choice: 'forces', 'stresses' or None (cancel).'''
    from tkinter import messagebox

    answer = messagebox.askyesnocancel(
        title='Which loads are right?',
        message=name + ': ' + NOTE + '.\n' + readings(main, shell) +
        '\n\nYes: the forces are right.\nNo: the stresses are right.\nCancel: change nothing.')
    if answer is None or answer == '':
        return None
    return 'forces' if answer else 'stresses'


def warn(cylinders):
    if cylinders:
        warnings.warn(message(cylinders), ConeUnitFaultWarning, stacklevel=3)


def faulty_in_properties(shell_structures):
    '''[(line, main, shell)] of the saved cylinder properties of a project.'''
    return [(line, data['Main class'], data['Shell']) for line, data in shell_structures.items()
            if data is not None and data.get('Shell') is not None and has_fault(data['Main class'], data['Shell'])]


def faulty_in_lines(line_bundles):
    '''[(line, main, shell)] of hydrated line bundles.'''
    return [(line, bundle[5].get_main_properties(), bundle[5].ShellObj.get_main_properties())
            for line, bundle in line_bundles.items() if cylinder_has_fault(bundle[5])]
