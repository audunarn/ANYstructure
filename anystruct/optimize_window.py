# This is where the optimization is done.
import math
import tkinter as tk
from _tkinter import TclError
import numpy as np
import copy, time, os, datetime
from tkinter import messagebox
from tkinter import ttk
from tkinter.filedialog import askopenfilenames
from multiprocessing import cpu_count

try:
    from anystruct import solver_feedback
    from anystruct.calc_structure import CalcScantlings, AllStructure
    import anystruct.example_data as test
    import anystruct.example_data as ex
    import anystruct.helper as hlp
    import anystruct.line_structure as line_structure
    import anystruct.ml_models as ml_models
    import anystruct.optimize as op
except ModuleNotFoundError:
    from ANYstructure.anystruct import solver_feedback
    from ANYstructure.anystruct.calc_structure import CalcScantlings, AllStructure
    import ANYstructure.anystruct.example_data as test
    import ANYstructure.anystruct.example_data as ex
    import ANYstructure.anystruct.helper as hlp
    import ANYstructure.anystruct.line_structure as line_structure
    import ANYstructure.anystruct.ml_models as ml_models
    import ANYstructure.anystruct.optimize as op


class CreateOptimizeWindow():
    '''
    This class initiates the single optimization window.
    '''

    def __init__(self, master, app=None):
        super(CreateOptimizeWindow, self).__init__()
        if __name__ == '__main__':
            Plate = CalcScantlings(ex.obj_dict)
            Stiffener = None  # CalcScantlings(ex.obj_dict)
            Girder = None  # CalcScantlings(ex.obj_dict_heavy)
            self._initial_calc_obj = AllStructure(Plate=Plate, Stiffener=Stiffener, Girder=Girder,
                                                  main_dict=ex.prescriptive_main_dict)

            # self._initial_calc_obj = test.get_structure_calc_object(heavy=True)
            self._lateral_pressure = 0.2
            self._fatigue_object = test.get_fatigue_object()
            self._fatigue_pressure = test.get_fatigue_pressures()
            self._slamming_pressure = test.get_slamming_pressure()
            self._root_dir = os.path.dirname(os.path.abspath(__file__))
            image_dir = self._root_dir + '\\images\\'
            self._initial_calc_obj.lat_press = self._lateral_pressure  # MPa
            self._ML_buckling = ml_models.load_buckling_models((self._root_dir,))
            self._ML_classes = ml_models.default_ml_class_messages()
        else:
            self.app = app

            active_bundle = app._line_to_struc[app._active_line]
            # A copy: the model changes only when the result is accepted.
            self._initial_calc_obj = copy.deepcopy(line_structure.structure(active_bundle))
            self._fatigue_object = line_structure.fatigue(active_bundle)
            try:
                self._fatigue_pressure = app.get_fatigue_pressures(app._active_line,
                                                                   self._fatigue_object.get_accelerations())
            except AttributeError:
                self._fatigue_pressure = None
            try:
                self._lateral_pressure = self.app.get_highest_pressure(self.app._active_line)['normal'] / 1e6
            except KeyError:
                self._lateral_pressure = 0
            try:

                if self.app.get_highest_pressure(self.app._active_line)['slamming'] is None:
                    self._slamming_pressure = 0
                else:
                    self._slamming_pressure = self.app.get_highest_pressure(self.app._active_line)['slamming']
            except KeyError:
                self._slamming_pressure = 0
            image_dir = app._root_dir + '\\images\\'
            self._root_dir = app._root_dir
            self._ML_buckling = app._ML_buckling
            self._made_for = app._active_line, solver_feedback.line_state(app, app._active_line)

        self._predefined_stiffener_iter = None
        self._is_unstiffened_plate = self._initial_calc_obj.Stiffener is None
        self._has_girder = self._initial_calc_obj.Girder is not None

        self._frame = master
        solver_feedback.cancel_callbacks_on_close(master)
        if self._is_unstiffened_plate:
            window_title = "Optimize unstiffened plate"
        elif self._has_girder:
            window_title = "Optimize structure with girder"
        else:
            window_title = "Optimize structure"
        self._frame.wm_title(window_title)
        self._frame.geometry('1600x1000')
        self._frame.grab_set()

        self._opt_runned = False
        self._running_time_after_id = None
        self._opt_results = ()
        self._opt_actual_running_time = tk.Label(self._frame, text='', font='Verdana 12 bold')

        self._draw_scale = 500
        self._canvas_dim = (500, 450)
        self._canvas_opt = tk.Canvas(self._frame, width=self._canvas_dim[0], height=self._canvas_dim[1],
                                     background='azure', relief='groove', borderwidth=2)

        tk.Frame(self._frame, width=770, height=5, bg="grey", colormap="new").place(x=20, y=127)
        tk.Frame(self._frame, width=770, height=5, bg="grey", colormap="new").place(x=20, y=167)

        self._canvas_opt.place(x=10, y=300)

        algorithms = ('anysmart', 'scipy_de', 'random', 'random_no_delta', 'anydetail')

        tk.Label(self._frame, text='-- Structural optimizer --', font='Verdana 15 bold').place(x=10, y=10)

        if self._initial_calc_obj.Stiffener is not None:
            self._spacing = self._initial_calc_obj.Plate.get_s()
            self._pl_thk = self._initial_calc_obj.Plate.get_pl_thk()
            self._stf_web_h = self._initial_calc_obj.Stiffener.get_web_h()
            self._stf_web_thk = self._initial_calc_obj.Stiffener.get_web_thk()
            self._fl_w = self._initial_calc_obj.Stiffener.get_fl_w()
            self._fl_thk = self._initial_calc_obj.Stiffener.get_fl_thk()
        else:
            self._spacing = self._initial_calc_obj.Plate.get_s()
            self._pl_thk = self._initial_calc_obj.Plate.get_pl_thk()
            self._stf_web_h = 0
            self._stf_web_thk = 0
            self._fl_w = 0
            self._fl_thk = 0

        if self._has_girder:
            self._girder_web_h = self._initial_calc_obj.Girder.get_web_h()
            self._girder_web_thk = self._initial_calc_obj.Girder.get_web_thk()
            self._girder_fl_w = self._initial_calc_obj.Girder.get_fl_w()
            self._girder_fl_thk = self._initial_calc_obj.Girder.get_fl_thk()
        else:
            self._girder_web_h = 0
            self._girder_web_thk = 0
            self._girder_fl_w = 0
            self._girder_fl_thk = 0

        # upper and lower bounds for optimization
        # [0.6, 0.012, 0.3, 0.01, 0.1, 0.01]
        self._new_spacing_upper = tk.DoubleVar()
        self._new_spacing_lower = tk.DoubleVar()
        self._new_pl_thk_upper = tk.DoubleVar()
        self._new_pl_thk_lower = tk.DoubleVar()
        self._new_web_h_upper = tk.DoubleVar()
        self._new_web_h_lower = tk.DoubleVar()
        self._new_web_thk_upper = tk.DoubleVar()
        self._new_web_thk_lower = tk.DoubleVar()
        self._new_fl_w_upper = tk.DoubleVar()
        self._new_fl_w_lower = tk.DoubleVar()
        self._new_fl_thk_upper = tk.DoubleVar()
        self._new_fl_thk_lower = tk.DoubleVar()
        self._new_girder_web_h_upper = tk.DoubleVar()
        self._new_girder_web_h_lower = tk.DoubleVar()
        self._new_girder_web_thk_upper = tk.DoubleVar()
        self._new_girder_web_thk_lower = tk.DoubleVar()
        self._new_girder_fl_w_upper = tk.DoubleVar()
        self._new_girder_fl_w_lower = tk.DoubleVar()
        self._new_girder_fl_thk_upper = tk.DoubleVar()
        self._new_girder_fl_thk_lower = tk.DoubleVar()
        self._new_span = tk.DoubleVar()
        self._new_width_lg = tk.DoubleVar()
        self._new_algorithm = tk.StringVar()
        self._new_algorithm_random_trials = tk.IntVar()
        self._new_swarm_size = tk.IntVar()
        self._new_omega = tk.DoubleVar()
        self._new_phip = tk.DoubleVar()
        self._new_phig = tk.DoubleVar()
        self._new_maxiter = tk.IntVar()
        self._new_minstep = tk.DoubleVar()
        self._new_minfunc = tk.DoubleVar()
        self._new_slamming_pressure = tk.DoubleVar()
        self._new_fatigue_int_press = tk.DoubleVar()
        self._new_fatigue_ext_press = tk.DoubleVar()

        ent_w = 10
        self._ent_spacing_upper = tk.Entry(self._frame, textvariable=self._new_spacing_upper, width=ent_w)
        self._ent_spacing_lower = tk.Entry(self._frame, textvariable=self._new_spacing_lower, width=ent_w)

        self._ent_pl_thk_upper = tk.Entry(self._frame, textvariable=self._new_pl_thk_upper, width=ent_w)
        self._ent_pl_thk_lower = tk.Entry(self._frame, textvariable=self._new_pl_thk_lower, width=ent_w)

        self._ent_web_h_upper = tk.Entry(self._frame, textvariable=self._new_web_h_upper, width=ent_w)
        self._ent_web_h_lower = tk.Entry(self._frame, textvariable=self._new_web_h_lower, width=ent_w)

        self._ent_web_thk_upper = tk.Entry(self._frame, textvariable=self._new_web_thk_upper, width=ent_w)
        self._ent_web_thk_lower = tk.Entry(self._frame, textvariable=self._new_web_thk_lower, width=ent_w)

        self._ent_fl_w_upper = tk.Entry(self._frame, textvariable=self._new_fl_w_upper, width=ent_w)
        self._ent_fl_w_lower = tk.Entry(self._frame, textvariable=self._new_fl_w_lower, width=ent_w)

        self._ent_fl_thk_upper = tk.Entry(self._frame, textvariable=self._new_fl_thk_upper, width=ent_w)
        self._ent_fl_thk_lower = tk.Entry(self._frame, textvariable=self._new_fl_thk_lower, width=ent_w)

        girder_ent_w = 8
        self._ent_girder_web_h_upper = tk.Entry(self._frame, textvariable=self._new_girder_web_h_upper,
                                                width=girder_ent_w)
        self._ent_girder_web_h_lower = tk.Entry(self._frame, textvariable=self._new_girder_web_h_lower,
                                                width=girder_ent_w)
        self._ent_girder_web_thk_upper = tk.Entry(self._frame, textvariable=self._new_girder_web_thk_upper,
                                                  width=girder_ent_w)
        self._ent_girder_web_thk_lower = tk.Entry(self._frame, textvariable=self._new_girder_web_thk_lower,
                                                  width=girder_ent_w)
        self._ent_girder_fl_w_upper = tk.Entry(self._frame, textvariable=self._new_girder_fl_w_upper,
                                               width=girder_ent_w)
        self._ent_girder_fl_w_lower = tk.Entry(self._frame, textvariable=self._new_girder_fl_w_lower,
                                               width=girder_ent_w)
        self._ent_girder_fl_thk_upper = tk.Entry(self._frame, textvariable=self._new_girder_fl_thk_upper,
                                                 width=girder_ent_w)
        self._ent_girder_fl_thk_lower = tk.Entry(self._frame, textvariable=self._new_girder_fl_thk_lower,
                                                 width=girder_ent_w)

        self._ent_span = tk.Entry(self._frame, textvariable=self._new_span, width=ent_w)
        self._ent_width_lg = tk.Entry(self._frame, textvariable=self._new_width_lg, width=ent_w)
        self._ent_slamming_pressure = tk.Entry(self._frame, textvariable=self._new_slamming_pressure, width=ent_w)

        # additional choices for the random and pso algorithm
        self._ent_algorithm = tk.OptionMenu(self._frame, self._new_algorithm, command=self.selected_algorithm,
                                            *algorithms)
        self._ent_random_trials = tk.Entry(self._frame, textvariable=self._new_algorithm_random_trials)

        pso_width = 10
        self._ent_swarm_size = tk.Entry(self._frame, textvariable=self._new_swarm_size, width=pso_width)
        self._ent_omega = tk.Entry(self._frame, textvariable=self._new_omega, width=pso_width)
        self._ent_phip = tk.Entry(self._frame, textvariable=self._new_phip, width=pso_width)
        self._ent_phig = tk.Entry(self._frame, textvariable=self._new_phig, width=pso_width)
        self._ent_maxiter = tk.Entry(self._frame, textvariable=self._new_maxiter, width=pso_width)
        self._ent_minstep = tk.Entry(self._frame, textvariable=self._new_minstep, width=pso_width)
        self._ent_minfunc = tk.Entry(self._frame, textvariable=self._new_minfunc, width=pso_width)

        self._new_delta_spacing = tk.DoubleVar()
        self._new_delta_pl_thk = tk.DoubleVar()
        self._new_delta_web_h = tk.DoubleVar()
        self._new_delta_web_thk = tk.DoubleVar()
        self._new_delta_fl_w = tk.DoubleVar()
        self._new_delta_fl_thk = tk.DoubleVar()
        self._new_delta_girder_web_h = tk.DoubleVar()
        self._new_delta_girder_web_thk = tk.DoubleVar()
        self._new_delta_girder_fl_w = tk.DoubleVar()
        self._new_delta_girder_fl_thk = tk.DoubleVar()

        self._new_opt_spacing = tk.DoubleVar()
        self._new_opt_pl_thk = tk.DoubleVar()
        self._new_opt_web_h = tk.DoubleVar()
        self._new_opt_web_thk = tk.DoubleVar()
        self._new_opt_fl_w = tk.DoubleVar()
        self._new_opt_fl_thk = tk.DoubleVar()
        self._new_opt_girder_web_h = tk.DoubleVar()
        self._new_opt_girder_web_thk = tk.DoubleVar()
        self._new_opt_girder_fl_w = tk.DoubleVar()
        self._new_opt_girder_fl_thk = tk.DoubleVar()

        self._ent_delta_spacing = tk.Entry(self._frame, textvariable=self._new_delta_spacing, width=ent_w)
        self._ent_delta_pl_thk = tk.Entry(self._frame, textvariable=self._new_delta_pl_thk, width=ent_w)
        self._ent_delta_web_h = tk.Entry(self._frame, textvariable=self._new_delta_web_h, width=ent_w)
        self._ent_delta_web_thk = tk.Entry(self._frame, textvariable=self._new_delta_web_thk, width=ent_w)
        self._ent_delta_fl_w = tk.Entry(self._frame, textvariable=self._new_delta_fl_w, width=ent_w)
        self._ent_delta_fl_thk = tk.Entry(self._frame, textvariable=self._new_delta_fl_thk, width=ent_w)
        self._ent_delta_girder_web_h = tk.Entry(self._frame, textvariable=self._new_delta_girder_web_h,
                                                width=girder_ent_w)
        self._ent_delta_girder_web_thk = tk.Entry(self._frame, textvariable=self._new_delta_girder_web_thk,
                                                  width=girder_ent_w)
        self._ent_delta_girder_fl_w = tk.Entry(self._frame, textvariable=self._new_delta_girder_fl_w,
                                               width=girder_ent_w)
        self._ent_delta_girder_fl_thk = tk.Entry(self._frame, textvariable=self._new_delta_girder_fl_thk,
                                                 width=girder_ent_w)

        bg_col = 'pink'
        self._ent_opt_spacing = tk.Entry(self._frame, textvariable=self._new_opt_spacing, width=ent_w, bg=bg_col)
        self._ent_opt_pl_thk = tk.Entry(self._frame, textvariable=self._new_opt_pl_thk, width=ent_w, bg=bg_col)
        self._ent_opt_web_h = tk.Entry(self._frame, textvariable=self._new_opt_web_h, width=ent_w, bg=bg_col)
        self._ent_opt_web_thk = tk.Entry(self._frame, textvariable=self._new_opt_web_thk, width=ent_w, bg=bg_col)
        self._ent_opt_fl_w = tk.Entry(self._frame, textvariable=self._new_opt_fl_w, width=ent_w, bg=bg_col)
        self._ent_opt_fl_thk = tk.Entry(self._frame, textvariable=self._new_opt_fl_thk, width=ent_w, bg=bg_col)
        self._ent_opt_girder_web_h = tk.Entry(self._frame, textvariable=self._new_opt_girder_web_h,
                                              width=girder_ent_w, bg=bg_col)
        self._ent_opt_girder_web_thk = tk.Entry(self._frame, textvariable=self._new_opt_girder_web_thk,
                                                width=girder_ent_w, bg=bg_col)
        self._ent_opt_girder_fl_w = tk.Entry(self._frame, textvariable=self._new_opt_girder_fl_w,
                                             width=girder_ent_w, bg=bg_col)
        self._ent_opt_girder_fl_thk = tk.Entry(self._frame, textvariable=self._new_opt_girder_fl_thk,
                                               width=girder_ent_w, bg=bg_col)

        # stresses in plate and stiffener

        self._new_trans_stress_high = tk.DoubleVar()
        self._new_trans_stress_low = tk.DoubleVar()
        self._new_axial_stress = tk.DoubleVar()
        self._new_shear_stress = tk.DoubleVar()
        self._new_design_pressure = tk.DoubleVar()
        self._new_pressure_side = tk.StringVar()

        self._ent_trans_stress_high = tk.Entry(self._frame, textvariable=self._new_trans_stress_high, width=ent_w)
        self._ent_trans_stress_low = tk.Entry(self._frame, textvariable=self._new_trans_stress_low, width=ent_w)
        self._ent_axial_stress = tk.Entry(self._frame, textvariable=self._new_axial_stress, width=ent_w)
        self._ent_design_pressure = tk.Entry(self._frame, textvariable=self._new_design_pressure, width=ent_w)
        self._ent_design_pressure_side = tk.OptionMenu(self._frame, self._new_pressure_side,
                                                       *('both sides', 'plate side', 'stiffener side'))
        self._ent_shear_stress = tk.Entry(self._frame, textvariable=self._new_shear_stress, width=ent_w)

        start_x, start_y, dx, dy = 20, 100, 100, 40

        self._new_processes = tk.IntVar()
        self._new_processes.set(max(cpu_count() - 1, 1))

        # Weld consumable optimization bias.
        # 0.0 = pure weight optimization. No weld consumable calculations shall be performed.
        # 1.0 = pure estimated weld consumable optimization.
        self._new_weld_bias = tk.DoubleVar()
        self._new_weld_bias.set(0.0)
        self._new_weld_metric = tk.StringVar()
        self._new_weld_metric.set('Weld consumables')
        self._new_weld_study_delta = tk.DoubleVar()
        self._new_weld_study_delta.set(0.1)
        self._last_weight_weld_study_rows = None
        self._last_cost_study_report = None
        self._last_study_type = None

        # Optional addition for built-up welded stiffeners.
        # Keep False by default because many stiffeners may be rolled/profile sections.
        self._new_include_builtup_weld = tk.BooleanVar()
        self._new_include_builtup_weld.set(False)
        tk.Label(self._frame, text='Processes\n (CPUs)', font='Verdana 9 bold', bg='silver') \
            .place(x=start_x + 8.3 * dx, y=start_y - 1.1 * dy)
        tk.Entry(self._frame, textvariable=self._new_processes, width=12, bg='silver') \
            .place(x=start_x + 8.3 * dx, y=start_y - 0.3 * dy)

        tk.Label(self._frame, text='Upper bounds [mm]', font='Verdana 9').place(x=start_x, y=start_y)
        tk.Label(self._frame, text='Iteration delta [mm]', font='Verdana 9').place(x=start_x, y=start_y + dy)
        tk.Label(self._frame, text='Lower bounds [mm]', font='Verdana 9').place(x=start_x, y=start_y + 2 * dy)
        tk.Label(self._frame, text='Spacing [mm]', font='Verdana 7 bold').place(x=start_x + 1.97 * dx,
                                                                                y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='Plate thk. [mm]', font='Verdana 7 bold').place(x=start_x + 2.97 * dx,
                                                                                   y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='Web height [mm]', font='Verdana 7 bold').place(x=start_x + 3.97 * dx,
                                                                                   y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='Web thk. [mm]', font='Verdana 7 bold').place(x=start_x + 4.97 * dx,
                                                                                 y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='Flange width [mm]', font='Verdana 7 bold').place(x=start_x + 5.97 * dx,
                                                                                     y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='Flange thk. [mm]', font='Verdana 7 bold').place(x=start_x + 6.97 * dx,
                                                                                    y=start_y - 0.6 * dy)
        tk.Label(self._frame, text='--------- Number of combinations to run --------->\n'
                                   'RP-C203 can run many combinations, 1M+.\n'
                                   'ML-Numeric is about as fast as RP-C203.',
                 font='Verdana 9 bold').place(x=start_x + 0.1 * dx, y=start_y + 2.8 * dy, anchor=tk.NW)

        self._runnig_time_label = tk.Label(
            self._frame,
            text='',
            font='Verdana 12 bold',
            fg='red',
            wraplength=360,
            justify=tk.CENTER,
        )
        self._runnig_time_label.place(x=430, y=start_y + 2.55 * dy, width=380)
        # tk.Label(self._frame, text='seconds ',font='Verdana 9 bold').place(x=start_x+6*dx, y=start_y + 2.8 * dy)
        self._result_label = tk.Label(
            self._frame,
            text='',
            font='Verdana 9 bold',
            wraplength=780,
            justify=tk.LEFT,
        )
        self._result_label.place(x=start_x, y=start_y + 4.2 * dy)

        self._ent_spacing_upper.place(x=start_x + dx * 2, y=start_y)
        self._ent_delta_spacing.place(x=start_x + dx * 2, y=start_y + dy)
        self._ent_spacing_lower.place(x=start_x + dx * 2, y=start_y + 2 * dy)

        self._ent_pl_thk_upper.place(x=start_x + dx * 3, y=start_y)
        self._ent_delta_pl_thk.place(x=start_x + dx * 3, y=start_y + dy)
        self._ent_pl_thk_lower.place(x=start_x + dx * 3, y=start_y + 2 * dy)

        self._ent_web_h_upper.place(x=start_x + dx * 4, y=start_y)
        self._ent_delta_web_h.place(x=start_x + dx * 4, y=start_y + dy)
        self._ent_web_h_lower.place(x=start_x + dx * 4, y=start_y + 2 * dy)

        self._ent_web_thk_upper.place(x=start_x + dx * 5, y=start_y)
        self._ent_delta_web_thk.place(x=start_x + dx * 5, y=start_y + dy)
        self._ent_web_thk_lower.place(x=start_x + dx * 5, y=start_y + 2 * dy)

        self._ent_fl_w_upper.place(x=start_x + dx * 6, y=start_y)
        self._ent_delta_fl_w.place(x=start_x + dx * 6, y=start_y + dy)
        self._ent_fl_w_lower.place(x=start_x + dx * 6, y=start_y + 2 * dy)

        self._ent_fl_thk_upper.place(x=start_x + dx * 7, y=start_y)
        self._ent_delta_fl_thk.place(x=start_x + dx * 7, y=start_y + dy)
        self._ent_fl_thk_lower.place(x=start_x + dx * 7, y=start_y + 2 * dy)

        if self._has_girder:
            girder_x, girder_y, girder_dx, girder_dy = 1270, 335, 72, 30
            tk.Label(self._frame, text='Girder iteration [mm]', font='Verdana 9 bold').place(x=girder_x,
                                                                                             y=girder_y - 38)
            tk.Label(self._frame, text='Upper', font='Verdana 8').place(x=girder_x, y=girder_y)
            tk.Label(self._frame, text='Delta', font='Verdana 8').place(x=girder_x, y=girder_y + girder_dy)
            tk.Label(self._frame, text='Lower', font='Verdana 8').place(x=girder_x, y=girder_y + 2 * girder_dy)
            tk.Label(self._frame, text='Web h', font='Verdana 7 bold').place(x=girder_x + girder_dx,
                                                                             y=girder_y - 18)
            tk.Label(self._frame, text='Web t', font='Verdana 7 bold').place(x=girder_x + 2 * girder_dx,
                                                                             y=girder_y - 18)
            tk.Label(self._frame, text='Fl. w', font='Verdana 7 bold').place(x=girder_x + 3 * girder_dx,
                                                                             y=girder_y - 18)
            tk.Label(self._frame, text='Fl. t', font='Verdana 7 bold').place(x=girder_x + 4 * girder_dx,
                                                                             y=girder_y - 18)

            self._ent_girder_web_h_upper.place(x=girder_x + girder_dx, y=girder_y)
            self._ent_delta_girder_web_h.place(x=girder_x + girder_dx, y=girder_y + girder_dy)
            self._ent_girder_web_h_lower.place(x=girder_x + girder_dx, y=girder_y + 2 * girder_dy)
            self._ent_girder_web_thk_upper.place(x=girder_x + 2 * girder_dx, y=girder_y)
            self._ent_delta_girder_web_thk.place(x=girder_x + 2 * girder_dx, y=girder_y + girder_dy)
            self._ent_girder_web_thk_lower.place(x=girder_x + 2 * girder_dx, y=girder_y + 2 * girder_dy)
            self._ent_girder_fl_w_upper.place(x=girder_x + 3 * girder_dx, y=girder_y)
            self._ent_delta_girder_fl_w.place(x=girder_x + 3 * girder_dx, y=girder_y + girder_dy)
            self._ent_girder_fl_w_lower.place(x=girder_x + 3 * girder_dx, y=girder_y + 2 * girder_dy)
            self._ent_girder_fl_thk_upper.place(x=girder_x + 4 * girder_dx, y=girder_y)
            self._ent_delta_girder_fl_thk.place(x=girder_x + 4 * girder_dx, y=girder_y + girder_dy)
            self._ent_girder_fl_thk_lower.place(x=girder_x + 4 * girder_dx, y=girder_y + 2 * girder_dy)

        ###

        # tk.Label(self._frame,text='Optimized result:\n')\
        #     .place(x=start_x,y=start_y+ver_mult*dy*0.9)
        dx_mult = 0.7
        tk.Label(self._frame, text='Optimized values').place(x=start_x, y=start_y + 17 * dy)

        tk.Label(self._frame, text='s').place(x=start_x, y=start_y + 18 * dy)
        tk.Label(self._frame, text='pl_thk').place(x=start_x, y=start_y + 19 * dy)
        self._ent_opt_spacing.place(x=start_x + dx_mult * dx, y=start_y + 18 * dy)
        self._ent_opt_pl_thk.place(x=start_x + dx_mult * dx, y=start_y + 19 * dy)

        tk.Label(self._frame, text='web_h').place(x=start_x + 2 * dx_mult * dx, y=start_y + 18 * dy)
        tk.Label(self._frame, text='web_htk').place(x=start_x + 2 * dx_mult * dx, y=start_y + 19 * dy)
        self._ent_opt_web_h.place(x=start_x + 3 * dx_mult * dx, y=start_y + 18 * dy)
        self._ent_opt_web_thk.place(x=start_x + 3 * dx_mult * dx, y=start_y + 19 * dy)

        tk.Label(self._frame, text='fl_thk').place(x=start_x + 4 * dx_mult * dx, y=start_y + 18 * dy)
        tk.Label(self._frame, text='fl_ttk.').place(x=start_x + 4 * dx_mult * dx, y=start_y + 19 * dy)
        self._ent_opt_fl_w.place(x=start_x + 5 * dx_mult * dx, y=start_y + 18 * dy)
        self._ent_opt_fl_thk.place(x=start_x + 5 * dx_mult * dx, y=start_y + 19 * dy)

        if self._has_girder:
            girder_result_y = start_y + 20.1 * dy
            tk.Label(self._frame, text='girder web_h').place(x=start_x, y=girder_result_y)
            tk.Label(self._frame, text='girder web_t').place(x=start_x, y=girder_result_y + dy)
            self._ent_opt_girder_web_h.place(x=start_x + 1.05 * dx, y=girder_result_y)
            self._ent_opt_girder_web_thk.place(x=start_x + 1.05 * dx, y=girder_result_y + dy)
            tk.Label(self._frame, text='girder fl_w').place(x=start_x + 2.45 * dx, y=girder_result_y)
            tk.Label(self._frame, text='girder fl_t').place(x=start_x + 2.45 * dx, y=girder_result_y + dy)
            self._ent_opt_girder_fl_w.place(x=start_x + 3.55 * dx, y=girder_result_y)
            self._ent_opt_girder_fl_thk.place(x=start_x + 3.55 * dx, y=girder_result_y + dy)

        # Labels for the pso

        self._lb_swarm_size = tk.Label(self._frame, text='swarm size')
        self._lb_omega = tk.Label(self._frame, text='omega')
        self._lb_phip = tk.Label(self._frame, text='phip')
        self._lb_phig = tk.Label(self._frame, text='phig')
        self._lb_maxiter = tk.Label(self._frame, text='maxiter')
        self._lb_minstep = tk.Label(self._frame, text='minstep')
        self._lb_minfunc = tk.Label(self._frame, text='minfunc')

        ###

        tk.Label(self._frame, text='Sigma,y1_Sd - large transversal stress', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 11.5 * dy)
        tk.Label(self._frame, text='MPa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 11.5 * dy)

        tk.Label(self._frame, text='Sigma,y2_Sd - small transversal stress', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 12.5 * dy)
        tk.Label(self._frame, text='MPa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 12.5 * dy)

        tk.Label(self._frame, text='Sigma,x_Sd - axial stress', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 13.5 * dy)
        tk.Label(self._frame, text='MPa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 13.5 * dy)

        tk.Label(self._frame, text='Tau,xy - shear stress', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 14.5 * dy)
        tk.Label(self._frame, text='MPa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 14.5 * dy)

        tk.Label(self._frame, text='Applied pressure ', font='Verdana 9 bold') \
            .place(x=start_x + dx * 5, y=start_y + 15.5 * dy)
        tk.Label(self._frame, text='MPa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 15.5 * dy)
        tk.Label(self._frame, text='Plate or stiffener side (p/s): ', font='Verdana 9 bold') \
            .place(x=start_x + dx * 5, y=start_y + 19.5 * dy)

        tk.Label(self._frame, text='Span: ', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 16.5 * dy)
        tk.Label(self._frame, text='m', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 16.5 * dy)

        tk.Label(self._frame, text='Girder length,Lg: ', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 17.5 * dy)
        tk.Label(self._frame, text='m', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 17.5 * dy)

        tk.Label(self._frame, text='Slamming pressure ', font='Verdana 9') \
            .place(x=start_x + dx * 5, y=start_y + 18.5 * dy)
        tk.Label(self._frame, text='Pa', font='Verdana 9') \
            .place(x=start_x + dx * 9, y=start_y + 18.5 * dy)

        if self._fatigue_pressure is not None:
            tk.Label(self._frame,
                     text='Fatigue pressure: internal= ' + str(self._fatigue_pressure['p_int']) + ' external= '
                          + str(self._fatigue_pressure['p_ext']),
                     font='Verdana 7', wraplength=520, justify=tk.LEFT) \
                .place(x=start_x + dx * 5, y=start_y + 20.6 * dy)
        else:
            tk.Label(self._frame, text='Fatigue pressure: internal= ' + str(0) + ' external= '
                                       + str(0),
                     font='Verdana 7', wraplength=520, justify=tk.LEFT) \
                .place(x=start_x + dx * 5, y=start_y + 20.6 * dy)

        self._ent_trans_stress_high.place(x=start_x + dx * 8, y=start_y + 11.5 * dy)
        self._ent_trans_stress_low.place(x=start_x + dx * 8, y=start_y + 12.5 * dy)
        self._ent_axial_stress.place(x=start_x + dx * 8, y=start_y + 13.5 * dy)
        self._ent_shear_stress.place(x=start_x + dx * 8, y=start_y + 14.5 * dy)
        self._ent_design_pressure.place(x=start_x + dx * 8, y=start_y + 15.5 * dy)
        self._ent_design_pressure_side.place(x=start_x + dx * 8, y=start_y + 19.35 * dy)
        self._ent_span.place(x=start_x + dx * 8, y=start_y + 16.5 * dy)
        self._ent_width_lg.place(x=start_x + dx * 8, y=start_y + 17.5 * dy)
        self._ent_slamming_pressure.place(x=start_x + dx * 8, y=start_y + 18.5 * dy)

        # setting default values
        init_dim = float(50)  # mm
        init_thk = float(5)  # mm
        self._new_delta_spacing.set(5)
        self._new_delta_pl_thk.set(init_thk)
        self._new_delta_web_h.set(init_dim)
        self._new_delta_web_thk.set(init_thk)
        self._new_delta_fl_w.set(init_dim)
        self._new_delta_fl_thk.set(init_thk)
        self._new_delta_girder_web_h.set(100)
        self._new_delta_girder_web_thk.set(init_thk)
        self._new_delta_girder_fl_w.set(init_dim)
        self._new_delta_girder_fl_thk.set(init_thk)
        self._new_trans_stress_high.set(self._initial_calc_obj.Plate.sigma_y1)
        self._new_trans_stress_low.set(self._initial_calc_obj.Plate.sigma_y2)
        self._new_axial_stress.set(self._initial_calc_obj.Plate.sigma_x1)

        self._new_shear_stress.set(self._initial_calc_obj.Plate.tau_xy)

        self._new_design_pressure.set(self._lateral_pressure)
        self._new_slamming_pressure.set(self._slamming_pressure)
        if self._fatigue_pressure is None:
            self._new_fatigue_ext_press.set(0), self._new_fatigue_int_press.set(0)
        else:
            self._new_fatigue_int_press.set(self._fatigue_pressure['p_int']), \
                self._new_fatigue_ext_press.set(self._fatigue_pressure['p_ext'])

        self._new_spacing_upper.set(round(self._spacing * 1000, 5))
        self._new_spacing_lower.set(round(max(self._spacing * 1000, 0), 5))
        self._new_pl_thk_upper.set(30)
        self._new_pl_thk_lower.set(10)
        self._new_web_h_upper.set(500)
        self._new_web_h_lower.set(200)
        self._new_web_thk_upper.set(30)
        self._new_web_thk_lower.set(10)
        if self._initial_calc_obj.Stiffener is not None:
            if self._initial_calc_obj.Stiffener.get_stiffener_type() != 'FB':
                self._new_fl_w_upper.set(300)
                self._new_fl_w_lower.set(100)
                self._new_fl_thk_upper.set(30)
                self._new_fl_thk_lower.set(10)

        else:
            self._new_fl_w_upper.set(0)
            self._new_fl_w_lower.set(0)
            self._new_fl_thk_upper.set(0)
            self._new_fl_thk_lower.set(0)
        if self._is_unstiffened_plate:
            self._set_fixed_stiffener_iteration_bounds()
        if self._has_girder:
            self._set_girder_iteration_bounds()

        # The line's own setting, so that nothing changes unless the user chooses another side.
        self._new_pressure_side.set(self._initial_calc_obj.get_main_properties()['main dict']['pressure side'][0])
        self._new_width_lg.set(round(self._initial_calc_obj.Girder.girder_lg, 5) if self._has_girder else 10)
        self._new_span.set(round(self._initial_calc_obj.Plate.span, 5))
        self._new_algorithm.set('anysmart')
        self._new_algorithm_random_trials.set(100000)
        self._new_swarm_size.set(100)
        self._new_omega.set(0.5)
        self._new_phip.set(0.5)
        self._new_phig.set(0.5)
        self._new_maxiter.set(100)
        self._new_minstep.set(1e-8)
        self._new_minfunc.set(1e-8)

        self._new_delta_spacing.trace('w', self.schedule_running_time_update)
        self._new_delta_pl_thk.trace('w', self.schedule_running_time_update)
        self._new_delta_web_h.trace('w', self.schedule_running_time_update)
        self._new_delta_web_thk.trace('w', self.schedule_running_time_update)
        self._new_delta_fl_w.trace('w', self.schedule_running_time_update)
        self._new_delta_fl_thk.trace('w', self.schedule_running_time_update)

        self._new_spacing_upper.trace('w', self.schedule_running_time_update)
        self._new_spacing_lower.trace('w', self.schedule_running_time_update)
        self._new_pl_thk_upper.trace('w', self.schedule_running_time_update)
        self._new_pl_thk_lower.trace('w', self.schedule_running_time_update)
        self._new_web_h_upper.trace('w', self.schedule_running_time_update)
        self._new_web_h_lower.trace('w', self.schedule_running_time_update)
        self._new_web_thk_upper.trace('w', self.schedule_running_time_update)
        self._new_web_thk_lower.trace('w', self.schedule_running_time_update)
        self._new_fl_w_upper.trace('w', self.schedule_running_time_update)
        self._new_fl_w_lower.trace('w', self.schedule_running_time_update)
        self._new_fl_thk_upper.trace('w', self.schedule_running_time_update)
        self._new_fl_thk_lower.trace('w', self.schedule_running_time_update)
        self._new_delta_girder_web_h.trace('w', self.schedule_running_time_update)
        self._new_delta_girder_web_thk.trace('w', self.schedule_running_time_update)
        self._new_delta_girder_fl_w.trace('w', self.schedule_running_time_update)
        self._new_delta_girder_fl_thk.trace('w', self.schedule_running_time_update)
        self._new_girder_web_h_upper.trace('w', self.schedule_running_time_update)
        self._new_girder_web_h_lower.trace('w', self.schedule_running_time_update)
        self._new_girder_web_thk_upper.trace('w', self.schedule_running_time_update)
        self._new_girder_web_thk_lower.trace('w', self.schedule_running_time_update)
        self._new_girder_fl_w_upper.trace('w', self.schedule_running_time_update)
        self._new_girder_fl_w_lower.trace('w', self.schedule_running_time_update)
        self._new_girder_fl_thk_upper.trace('w', self.schedule_running_time_update)
        self._new_girder_fl_thk_lower.trace('w', self.schedule_running_time_update)

        self._new_algorithm_random_trials.trace('w', self.schedule_running_time_update)
        self._new_algorithm.trace('w', self.schedule_running_time_update)

        self.running_time_per_item = {'RP': 1.009943181818182e-5}
        self.running_time_no_filter_factor = 4.0
        initial_x = [self._spacing, self._pl_thk, self._stf_web_h, self._stf_web_thk, self._fl_w, self._fl_thk,
                     self._new_span.get(), self._new_width_lg.get()]
        if self._has_girder:
            initial_x.extend([self._girder_web_h, self._girder_web_thk, self._girder_fl_w, self._girder_fl_thk])
        self.initial_weight = op.calc_weight(initial_x)

        img_file_name = 'img_plate_and_stiffener.gif'
        if os.path.isfile('images/' + img_file_name):
            file_path = 'images/' + img_file_name
        else:
            file_path = self._root_dir + '/images/' + img_file_name
        photo = tk.PhotoImage(file=file_path)
        label = tk.Label(self._frame, image=photo)
        label.image = photo  # keep a reference!
        label.place(x=550, y=300)

        tk.Label(self._frame, text='Select algorithm', font='Verdana 8 bold').place(x=1120, y=125)
        self._ent_algorithm.place(x=1120, y=150)
        self.algorithm_random_label = tk.Label(self._frame, text='Number of trials')

        tk.Button(self._frame, text='algorithm information', command=self.algorithm_info, bg='white') \
            .place(x=1120, y=195, width=140)

        # ---------------------------------------------------------------------
        # Optimization objective bias
        # ---------------------------------------------------------------------
        objective_x = 1320
        objective_y = 125

        tk.Label(
            self._frame,
            text='Optimization objective',
            font='Verdana 8 bold',
        ).place(x=objective_x, y=objective_y)

        tk.Label(
            self._frame,
            text='Weight',
            font='Verdana 7',
        ).place(x=objective_x - 35, y=objective_y + 38)

        self._weld_bias_slider = tk.Scale(
            self._frame,
            variable=self._new_weld_bias,
            from_=0.0,
            to=1.0,
            resolution=0.05,
            orient=tk.HORIZONTAL,
            length=170,
            showvalue=False,
            command=self._update_weld_bias_label,
        )
        self._weld_bias_slider.place(x=objective_x + 28, y=objective_y + 20)

        tk.Label(
            self._frame,
            text='Weld',
            font='Verdana 7',
        ).place(x=objective_x + 205, y=objective_y + 38)

        self._weld_bias_value_label = tk.Label(
            self._frame,
            text='Weld bias: 0.0',
            font='Verdana 8 bold',
        )
        self._weld_bias_value_label.place(x=objective_x, y=objective_y + 70)

        self._weld_bias_info_label = tk.Label(
            self._frame,
            text=self._get_weld_bias_text(),
            font='Verdana 7',
            wraplength=270,
            justify=tk.LEFT,
        )
        self._weld_bias_info_label.place(x=objective_x, y=objective_y + 92)

        self._weld_metric_menu = tk.OptionMenu(
            self._frame,
            self._new_weld_metric,
            'Weld consumables',
            'Weld length',
            command=self._update_weld_bias_label,
        )
        self._weld_metric_menu.place(x=objective_x, y=objective_y + 118, width=150)

        tk.Checkbutton(
            self._frame,
            variable=self._new_include_builtup_weld,
        ).place(x=objective_x + 175, y=objective_y + 118)

        tk.Label(
            self._frame,
            text='Built-up weld',
            font='Verdana 7',
        ).place(x=objective_x + 200, y=objective_y + 122)

        self._new_weld_bias.trace('w', self._update_weld_bias_label)
        self._new_weld_metric.trace('w', self._update_weld_bias_label)

        self.run_button = tk.Button(self._frame, text='RUN OPTIMIZATION!', command=self.run_optimizaion, bg='red',
                                    font='Verdana 10 bold', fg='Yellow', relief="raised")
        self.run_button.place(x=815, y=145, width=250)
        self.run_results = tk.Button(self._frame, text='show calculated', command=self.plot_results, bg='white',
                                     font='Verdana 10', fg='black')
        self.run_results.place(x=815, y=190, width=150)
        self.weight_weld_study_button = tk.Button(
            self._frame,
            text='weight/weld study',
            command=self.run_weight_weld_study,
            bg='white',
            font='Verdana 10',
            fg='black',
        )
        self.weight_weld_study_button.place(x=815, y=235, width=150)
        tk.Label(self._frame, text='delta', font='Verdana 8').place(x=975, y=239)
        self._ent_weld_study_delta = tk.Entry(
            self._frame,
            textvariable=self._new_weld_study_delta,
            width=6,
            bg='white',
        )
        self._ent_weld_study_delta.place(x=1015, y=238)
        self.show_previous_weld_study_button = tk.Button(
            self._frame,
            text='show previous study',
            command=self.show_previous_weight_weld_study,
            bg='white',
            font='Verdana 10',
            fg='black',
        )
        self.show_previous_weld_study_button.place(x=970, y=190, width=150)
        self.cost_study_button = tk.Button(
            self._frame,
            text='cost study',
            command=self.open_cost_study_window,
            bg='white',
            font='Verdana 10',
            fg='black',
        )
        self.cost_study_button.place(x=970, y=270, width=150)
        if self._is_unstiffened_plate:
            self._disable_stiffener_iteration_controls()
        self._opt_actual_running_time.place(x=970, y=75)

        self.close_and_save = tk.Button(self._frame, text='Return and replace initial structure with optimized',
                                        command=self.save_and_close, bg='green', font='Verdana 10', fg='yellow')
        self.close_and_save.place(x=start_x + dx * 5, y=10)

        tk.Button(self._frame, text='Open predefined stiffeners example',
                  command=self.open_example_file, bg='white', font='Verdana 10') \
            .place(x=1010, y=10)

        # Selection of constraints
        self._new_check_sec_mod = tk.BooleanVar()
        self._new_check_min_pl_thk = tk.BooleanVar()
        self._new_check_shear_area = tk.BooleanVar()
        self._new_check_buckling = tk.BooleanVar()
        self._new_check_buckling_semi_analytical = tk.BooleanVar()
        self._new_check_buckling_ml_cl = tk.BooleanVar()
        self._new_check_buckling_ml_numeric = tk.BooleanVar()
        self._new_check_fatigue = tk.BooleanVar()
        self._new_check_slamming = tk.BooleanVar()
        self._new_check_local_buckling = tk.BooleanVar()
        self._new_use_weight_filter = tk.BooleanVar()
        self._new_check_sec_mod.set(True)
        self._new_check_min_pl_thk.set(True)
        self._new_check_shear_area.set(True)
        self._new_check_buckling.set(True)
        self._new_check_fatigue.set(True)
        self._new_check_slamming.set(False)
        self._new_check_local_buckling.set(True)
        self._new_use_weight_filter.set(True)
        self._new_check_buckling_semi_analytical.set(False)
        self._new_check_buckling_ml_cl.set(False)
        self._new_check_buckling_ml_numeric.set(False)
        if self._is_unstiffened_plate:
            self._disable_stiffener_only_constraints()
        self._new_check_buckling_semi_analytical.trace('w', self.update_running_time)
        self._new_check_buckling_ml_cl.trace('w', self.update_running_time)
        self._new_check_buckling_ml_numeric.trace('w', self.update_running_time)
        self._new_use_weight_filter.trace('w', self.update_running_time)

        # ---------------------------------------------------------------------
        # Right-hand constraint and stress-scaling panel.
        # Keep this independent of the main start_y used above.  This avoids
        # overlap with the pressure-side selector and fatigue pressure text.
        # ---------------------------------------------------------------------
        constraint_x = 980
        constraint_chk_x = 1210
        constraint_y = 380
        constraint_dy = 34

        tk.Label(self._frame, text='Constraint checks', font='Verdana 9 bold') \
            .place(x=constraint_x, y=constraint_y - 28)

        tk.Label(self._frame, text='Check for minimum section modulus') \
            .place(x=constraint_x, y=constraint_y + 0 * constraint_dy)
        tk.Label(self._frame, text='Check for minimum plate thk.') \
            .place(x=constraint_x, y=constraint_y + 1 * constraint_dy)
        tk.Label(self._frame, text='Check for minimum shear area') \
            .place(x=constraint_x, y=constraint_y + 2 * constraint_dy)
        tk.Label(self._frame, text='Check for buckling (RP-C201)') \
            .place(x=constraint_x, y=constraint_y + 3 * constraint_dy)
        tk.Label(self._frame, text='Check for fatigue (RP-C203)') \
            .place(x=constraint_x, y=constraint_y + 4 * constraint_dy)
        tk.Label(self._frame, text='Check for bow slamming') \
            .place(x=constraint_x, y=constraint_y + 5 * constraint_dy)
        tk.Label(self._frame, text='Check for local stf. buckling') \
            .place(x=constraint_x, y=constraint_y + 6 * constraint_dy)
        tk.Label(self._frame, text='Use weight filter (for speed)') \
            .place(x=constraint_x, y=constraint_y + 7 * constraint_dy)
        tk.Label(self._frame, text='Check for buckling (SemiAnalytical S3/U3)') \
            .place(x=constraint_x, y=constraint_y + 8 * constraint_dy)
        tk.Label(self._frame, text='Check for buckling (ML-CL deactivated)') \
            .place(x=constraint_x, y=constraint_y + 9 * constraint_dy)
        tk.Label(self._frame, text='Check for buckling (ML-Numeric)') \
            .place(x=constraint_x, y=constraint_y + 10 * constraint_dy)

        # A plate without stiffener has none of these checks: they cannot be chosen.
        stiffener_state = tk.DISABLED if self._is_unstiffened_plate else tk.NORMAL
        tk.Checkbutton(self._frame, variable=self._new_check_sec_mod, state=stiffener_state) \
            .place(x=constraint_chk_x, y=constraint_y + 0 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_min_pl_thk) \
            .place(x=constraint_chk_x, y=constraint_y + 1 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_shear_area, state=stiffener_state) \
            .place(x=constraint_chk_x, y=constraint_y + 2 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_buckling) \
            .place(x=constraint_chk_x, y=constraint_y + 3 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_fatigue) \
            .place(x=constraint_chk_x, y=constraint_y + 4 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_slamming, state=stiffener_state) \
            .place(x=constraint_chk_x, y=constraint_y + 5 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_check_local_buckling, state=stiffener_state) \
            .place(x=constraint_chk_x, y=constraint_y + 6 * constraint_dy - 4)
        tk.Checkbutton(self._frame, variable=self._new_use_weight_filter) \
            .place(x=constraint_chk_x, y=constraint_y + 7 * constraint_dy - 4)
        self._chk_buckling_semi_analytical = tk.Checkbutton(
            self._frame,
            variable=self._new_check_buckling_semi_analytical,
            state='disabled' if self._has_girder else tk.NORMAL,
        )
        self._chk_buckling_semi_analytical.place(x=constraint_chk_x, y=constraint_y + 8 * constraint_dy - 4)
        self._chk_buckling_ml_cl = tk.Checkbutton(self._frame, variable=self._new_check_buckling_ml_cl,
                                                  state='disabled')
        self._chk_buckling_ml_cl.place(x=constraint_chk_x, y=constraint_y + 9 * constraint_dy - 4)
        self._chk_buckling_ml_numeric = tk.Checkbutton(
            self._frame,
            variable=self._new_check_buckling_ml_numeric,
            state='disabled' if self._has_girder else tk.NORMAL,
        )
        self._chk_buckling_ml_numeric.place(x=constraint_chk_x, y=constraint_y + 10 * constraint_dy - 4)

        # Stress scaling
        self._new_fup = tk.DoubleVar()
        self._new_fup.set(0.5)
        self._new_fdwn = tk.DoubleVar()
        self._new_fdwn.set(1)

        scaling_y = constraint_y + 12 * constraint_dy
        tk.Label(self._frame, text='Stress scaling', font='Verdana 9 bold') \
            .place(x=constraint_x, y=scaling_y - 28)
        tk.Label(self._frame, text='Factor when scaling stresses up, fup') \
            .place(x=constraint_x, y=scaling_y)
        ent_fup = tk.Entry(self._frame, textvariable=self._new_fup, width=10)
        ent_fup.place(x=constraint_chk_x, y=scaling_y)
        tk.Label(self._frame, text='Factor when scaling stresses up, fdown') \
            .place(x=constraint_x, y=scaling_y + constraint_dy)
        ent_fdwn = tk.Entry(self._frame, textvariable=self._new_fdwn, width=10)
        ent_fdwn.place(x=constraint_chk_x, y=scaling_y + constraint_dy)

        # tk.Button(self._frame,text='Iterate predefiened stiffeners',command=self.open_multiple_files ,bg='yellow')\
        #     .place(x=start_x, y=start_y - dy * 2)
        self._toggle_btn = tk.Button(self._frame, text="Iterate predefiened stiffeners", relief="raised",
                                     command=self.toggle, bg='salmon')
        self._toggle_btn.place(x=start_x, y=60)
        self._toggle_object, self._filez = self._initial_calc_obj, None
        if self._is_unstiffened_plate:
            self._toggle_btn.config(state=tk.DISABLED, text='Plate-only optimization')
        self.draw_properties()
        self.update_running_time()

    def _set_fixed_stiffener_iteration_bounds(self):
        for variable in (
                self._new_web_h_upper, self._new_web_h_lower, self._new_web_thk_upper, self._new_web_thk_lower,
                self._new_fl_w_upper, self._new_fl_w_lower, self._new_fl_thk_upper, self._new_fl_thk_lower):
            variable.set(0)

        for variable in (
                self._new_delta_web_h, self._new_delta_web_thk, self._new_delta_fl_w, self._new_delta_fl_thk):
            variable.set(5)

    def _set_girder_iteration_bounds(self):
        self._new_girder_web_h_upper.set(1000)
        self._new_girder_web_h_lower.set(500)
        self._new_girder_web_thk_upper.set(30)
        self._new_girder_web_thk_lower.set(10)

        if self._initial_calc_obj.Girder.get_stiffener_type() == 'FB':
            self._new_girder_fl_w_upper.set(0)
            self._new_girder_fl_w_lower.set(0)
            self._new_girder_fl_thk_upper.set(0)
            self._new_girder_fl_thk_lower.set(0)
        else:
            self._new_girder_fl_w_upper.set(300)
            self._new_girder_fl_w_lower.set(100)
            self._new_girder_fl_thk_upper.set(30)
            self._new_girder_fl_thk_lower.set(10)

    def _disable_stiffener_only_constraints(self):
        self._new_check_sec_mod.set(False)
        self._new_check_shear_area.set(False)
        self._new_check_slamming.set(False)
        self._new_check_local_buckling.set(False)
        self._new_weld_bias.set(0.0)

    def _disable_stiffener_iteration_controls(self):
        for entry in (
                self._ent_web_h_upper, self._ent_web_h_lower, self._ent_delta_web_h,
                self._ent_web_thk_upper, self._ent_web_thk_lower, self._ent_delta_web_thk,
                self._ent_fl_w_upper, self._ent_fl_w_lower, self._ent_delta_fl_w,
                self._ent_fl_thk_upper, self._ent_fl_thk_lower, self._ent_delta_fl_thk,
                self._ent_opt_web_h, self._ent_opt_web_thk, self._ent_opt_fl_w, self._ent_opt_fl_thk):
            entry.config(state=tk.DISABLED)

        for widget in (
                self._weld_bias_slider, self._weld_metric_menu, self.weight_weld_study_button,
                self.show_previous_weld_study_button, self.cost_study_button):
            widget.config(state=tk.DISABLED)

    def selected_algorithm(self, event):
        '''
        Action when selecting an algorithm.
        :return:
        '''
        start_x, start_y, dx, dy = 20, 100, 100, 40
        if self._new_algorithm.get() == 'random' or self._new_algorithm.get() == 'random_no_delta':
            self._ent_random_trials.place_forget()
            self.algorithm_random_label.place_forget()
            self._lb_swarm_size.place_forget()
            self._lb_omega.place_forget()
            self._lb_phip.place_forget()
            self._lb_phig.place_forget()
            self._lb_maxiter.place_forget()
            self._lb_minstep.place_forget()
            self._lb_minfunc.place_forget()
            self._ent_swarm_size.place_forget()
            self._ent_omega.place_forget()
            self._ent_phip.place_forget()
            self._ent_phig.place_forget()
            self._ent_maxiter.place_forget()
            self._ent_minstep.place_forget()
            self._ent_minfunc.place_forget()
            self.algorithm_random_label.config(text='Number of trials')
            self.algorithm_random_label.place(x=1320, y=300)
            self._ent_random_trials.place(x=1320, y=325, width=120)
        elif self._new_algorithm.get() == 'scipy_de':
            self._ent_random_trials.place_forget()
            self.algorithm_random_label.place_forget()
            self._lb_swarm_size.place_forget()
            self._lb_omega.place_forget()
            self._lb_phip.place_forget()
            self._lb_phig.place_forget()
            self._lb_maxiter.place_forget()
            self._lb_minstep.place_forget()
            self._lb_minfunc.place_forget()
            self._ent_swarm_size.place_forget()
            self._ent_omega.place_forget()
            self._ent_phip.place_forget()
            self._ent_phig.place_forget()
            self._ent_maxiter.place_forget()
            self._ent_minstep.place_forget()
            self._ent_minfunc.place_forget()
            self.algorithm_random_label.config(text='Max evaluations')
            self.algorithm_random_label.place(x=1320, y=300)
            self._ent_random_trials.place(x=1320, y=325, width=120)
        elif self._new_algorithm.get() == 'anysmart' or self._new_algorithm.get() == 'anydetail':
            self._ent_random_trials.place_forget()
            self.algorithm_random_label.place_forget()
            self._lb_swarm_size.place_forget()
            self._lb_omega.place_forget()
            self._lb_phip.place_forget()
            self._lb_phig.place_forget()
            self._lb_maxiter.place_forget()
            self._lb_minstep.place_forget()
            self._lb_minfunc.place_forget()
            self._ent_swarm_size.place_forget()
            self._ent_omega.place_forget()
            self._ent_phip.place_forget()
            self._ent_phig.place_forget()
            self._ent_maxiter.place_forget()
            self._ent_minstep.place_forget()
            self._ent_minfunc.place_forget()

        elif self._new_algorithm.get() == 'pso':
            y_label_x = 1320
            y_entry_x = 1420
            self._ent_random_trials.place_forget()

            self._lb_swarm_size.place(x=y_label_x, y=300)
            self._lb_omega.place(x=y_label_x, y=330)
            self._lb_phip.place(x=y_label_x, y=360)
            self._lb_phig.place(x=y_label_x, y=390)
            self._lb_maxiter.place(x=y_label_x, y=420)
            self._lb_minstep.place(x=y_label_x, y=450)
            self._lb_minfunc.place(x=y_label_x, y=480)

            self._ent_swarm_size.place(x=y_entry_x, y=300)
            self._ent_omega.place(x=y_entry_x, y=330)
            self._ent_phip.place(x=y_entry_x, y=360)
            self._ent_phig.place(x=y_entry_x, y=390)
            self._ent_maxiter.place(x=y_entry_x, y=420)
            self._ent_minstep.place(x=y_entry_x, y=450)
            self._ent_minfunc.place(x=y_entry_x, y=480)

    def modify_structure_object(self):
        ''' Chaning parameters in the structure object before running. '''
        pass

    def _get_material_factor_for_optimization(self):
        '''
        Returns the material factor used to select ML models and scale numeric UF.

        In normal GUI usage this follows the main application's material-factor selector.
        In standalone/test usage it falls back to the current calculation object's
        material factor.
        '''
        try:
            return float(self.app._new_material_factor.get())
        except Exception:
            try:
                return float(self._initial_calc_obj.Plate.mat_factor)
            except Exception:
                return 1.15

    def schedule_running_time_update(self, *args):
        """
        Debounce running-time updates.

        Tkinter variable traces fire on every keystroke. Without debouncing,
        the GUI repeatedly recomputes the number of combinations while the user
        is still typing, which makes the window feel frozen.
        """
        try:
            if self._running_time_after_id is not None:
                self._frame.after_cancel(self._running_time_after_id)
        except Exception:
            pass

        self._running_time_after_id = self._frame.after(
            500,
            self.update_running_time,
        )

    def _get_ml_algo_for_optimization(self):
        '''
        The main application may store ML models either as a flat dictionary:
            self._ML_buckling['cl SP buc int predictor']

        or as a material-factor dictionary:
            self._ML_buckling[1.15]['cl SP buc int predictor']

        The optimization code expects the flat dictionary for the selected material
        factor, so this helper returns the correct form.
        '''
        mat_fac = self._get_material_factor_for_optimization()

        try:
            if mat_fac in self._ML_buckling and isinstance(self._ML_buckling[mat_fac], dict):
                return self._ML_buckling[mat_fac]
        except Exception:
            pass

        try:
            mat_fac_key = str(mat_fac)
            if mat_fac_key in self._ML_buckling and isinstance(self._ML_buckling[mat_fac_key], dict):
                return self._ML_buckling[mat_fac_key]
        except Exception:
            pass

        return self._ML_buckling

    def _ensure_single_buckling_check(self):
        '''
        Only one buckling formulation should be active at a time:
            RP-C201, SemiAnalytical S3/U3, or ML-Numeric.
        '''
        if getattr(self, '_has_girder', False):
            switched_off = self._new_check_buckling_semi_analytical.get() or self._new_check_buckling_ml_numeric.get()
            if self._new_check_buckling_semi_analytical.get():
                self._new_check_buckling_semi_analytical.set(False)
            if self._new_check_buckling_ml_numeric.get():
                self._new_check_buckling_ml_numeric.set(False)
            if switched_off:
                tk.messagebox.showwarning(
                    title='Girder panel',
                    message='SemiAnalytical and ML-Numeric do not cover girder panels and are switched off. '
                            'Use DNV-RP-C201 - prescriptive, which covers girders.')
            return

        selected = [
            self._new_check_buckling.get(),
            self._new_check_buckling_semi_analytical.get(),
            False,
            self._new_check_buckling_ml_numeric.get(),
        ]

        if selected.count(True) > 1:
            tk.messagebox.showerror('You can only select one buckling type. Reselect.')

            if self._new_check_buckling.get():
                self._new_check_buckling.set(False)
                self._new_check_local_buckling.set(False)

            if self._new_check_buckling_semi_analytical.get():
                self._new_check_buckling_semi_analytical.set(False)

            if self._new_check_buckling_ml_numeric.get():
                self._new_check_buckling_ml_numeric.set(False)

    def _get_weld_bias_for_optimization(self):
        '''
        Return weld consumable bias in range [0, 1].

        0.0 = pure weight optimization.
              optimize.py shall preserve the old weight-only branch and avoid
              weld consumable calculations.
        1.0 = pure estimated weld consumable optimization.
        '''
        if getattr(self, '_is_unstiffened_plate', False):
            return 0.0
        try:
            return min(max(float(self._new_weld_bias.get()), 0.0), 1.0)
        except Exception:
            return 0.0

    def _get_weld_metric_for_optimization(self):
        try:
            return op.normalize_weld_metric(self._new_weld_metric.get())
        except Exception:
            return 'weld_consumables'

    def _get_weld_metric_text(self):
        return 'weld length' if self._get_weld_metric_for_optimization() == 'weld_length' else 'weld consumables'

    def _get_weld_metric_unit(self):
        return 'm' if self._get_weld_metric_for_optimization() == 'weld_length' else 'kg'

    def _get_weld_bias_text(self):
        '''
        User-readable explanation for the current weld consumable bias.
        '''
        weld_bias = self._get_weld_bias_for_optimization()
        weight_bias = 1.0 - weld_bias

        if weld_bias <= 0.0:
            return 'Pure weight optimization - no weld metric calculations'

        if weld_bias >= 1.0:
            return 'Pure ' + self._get_weld_metric_text() + ' optimization'

        return (
            'Mixed objective: '
            + str(round(100.0 * weight_bias, 0)) + '% weight / '
            + str(round(100.0 * weld_bias, 0)) + '% ' + self._get_weld_metric_text()
        )

    def _update_weld_bias_label(self, *args):
        '''
        Refresh labels when the weld-bias slider changes.
        '''
        try:
            self._weld_bias_value_label.config(
                text='Weld bias: ' + str(round(self._get_weld_bias_for_optimization(), 2))
            )
            self._weld_bias_info_label.config(
                text=self._get_weld_bias_text()
            )
        except Exception:
            pass

        try:
            self.schedule_running_time_update()
        except Exception:
            pass

    def _get_constraint_tuple(self):
        if getattr(self, '_is_unstiffened_plate', False):
            return (False, self._new_check_min_pl_thk.get(),
                    False, self._new_check_buckling.get(),
                    self._new_check_fatigue.get(), False, False,
                    self._new_check_buckling_semi_analytical.get(),
                    False, self._new_check_buckling_ml_numeric.get())

        if getattr(self, '_has_girder', False):
            return (self._new_check_sec_mod.get(), self._new_check_min_pl_thk.get(),
                    self._new_check_shear_area.get(), self._new_check_buckling.get(),
                    self._new_check_fatigue.get(), self._new_check_slamming.get(),
                    self._new_check_local_buckling.get(), False, False, False)

        return (self._new_check_sec_mod.get(), self._new_check_min_pl_thk.get(),
                self._new_check_shear_area.get(), self._new_check_buckling.get(),
                self._new_check_fatigue.get(), self._new_check_slamming.get(),
                self._new_check_local_buckling.get(), self._new_check_buckling_semi_analytical.get(),
                False, self._new_check_buckling_ml_numeric.get())

    def _get_fatigue_pressure_tuple(self):
        if self._fatigue_pressure is None:
            return None

        return ((self._fatigue_pressure['p_ext']['loaded'], self._fatigue_pressure['p_ext']['ballast'],
                 self._fatigue_pressure['p_ext']['part']),
                (self._fatigue_pressure['p_int']['loaded'], self._fatigue_pressure['p_int']['ballast'],
                 self._fatigue_pressure['p_int']['part']))

    def _prepare_structure_for_optimization(self):
        self._initial_calc_obj._overpressure_side = self._new_pressure_side.get()  # the window's copy
        span = self._new_span.get()
        for part in (self._initial_calc_obj.Plate, self._initial_calc_obj.Stiffener, self._initial_calc_obj.Girder):
            if part is not None:  # SemiAnalytical and ML build their candidates from each part
                part.set_span(span)
        selected_mat_fac = self._get_material_factor_for_optimization()
        self._initial_calc_obj.Plate.mat_factor = selected_mat_fac
        if self._initial_calc_obj.Stiffener is not None:
            self._initial_calc_obj.Stiffener.mat_factor = selected_mat_fac
        if self._initial_calc_obj.Girder is not None:
            self._initial_calc_obj.Girder.mat_factor = selected_mat_fac
        return selected_mat_fac

    def _run_optimizer_with_weld_bias(self, weld_bias, cost_factors=None):
        selected_mat_fac = self._prepare_structure_for_optimization()
        # What this run searches with, for the check of its result when it is returned.
        record = dict(pressure=self._new_design_pressure.get(), slamming=self._new_slamming_pressure.get(),
                                checks=self._get_constraint_tuple(), fat_press=self._get_fatigue_pressure_tuple(),
                                ml_algo=self._get_ml_algo_for_optimization(),
                                choice=None if getattr(self, 'app', None) is None
                                else solver_feedback.main_window_choice(self.app))
        results = solver_feedback.solve_unless_closed(
            self, op.run_optmizataion,
            self._initial_calc_obj, self.get_lower_bounds(),
                                   self.get_upper_bounds(), self._new_design_pressure.get(),
                                   self.get_deltas(), algorithm=self._new_algorithm.get(),
                                   trials=self._new_algorithm_random_trials.get(),
                                   side=self._new_pressure_side.get(),
                                   const_chk=self._get_constraint_tuple(), pso_options=self.pso_parameters,
                                   fatigue_obj=self._fatigue_object,
                                   fat_press_ext_int=self._get_fatigue_pressure_tuple(),
                                   slamming_press=self._new_slamming_pressure.get(),
                                   predefined_stiffener_iter=self._predefined_stiffener_iter,
                                   processes=self._new_processes.get(),
                                   use_weight_filter=self._new_use_weight_filter.get(),
                                   fdwn=self._new_fdwn.get(), fup=self._new_fup.get(),
                                   ml_algo=self._get_ml_algo_for_optimization(),
                                   material_factor=selected_mat_fac,
                                   weld_bias=weld_bias,
                                   builtup_stiffener=self._new_include_builtup_weld.get(),
                                   weld_metric=self._get_weld_metric_for_optimization(),
                                   cost_factors=cost_factors)
        if results and results[0] is not None:
            results[0].run_record = record  # follows the accepted candidate; a later run does not replace it
        return results

    def open_cost_study_window(self):
        cost_window = tk.Toplevel(self._frame)
        cost_window.title('Cost study')
        cost_window.geometry('360x170')
        solver_feedback.modal_child(cost_window, self._frame)

        steel_cost = tk.DoubleVar()
        weld_cost = tk.DoubleVar()
        steel_cost.set(1.0)
        weld_cost.set(1.0)

        tk.Label(cost_window, text='Steel cost per kg').place(x=20, y=25)
        tk.Entry(cost_window, textvariable=steel_cost, width=12).place(x=210, y=22)
        tk.Label(cost_window, text='Weld cost per ' + self._get_weld_metric_unit()).place(x=20, y=60)
        tk.Entry(cost_window, textvariable=weld_cost, width=12).place(x=210, y=57)

        def run_cost_study():
            try:
                cost_factors = op.normalize_cost_factors((steel_cost.get(), weld_cost.get()))
            except Exception:
                cost_factors = None

            if cost_factors is None:
                messagebox.showerror(
                    title='Cost study',
                    message='Enter non-negative costs. At least one cost must be larger than zero.',
                )
                return

            cost_window.destroy()
            self.run_cost_study(cost_factors)

        tk.Button(cost_window, text='Run cost optimization', command=run_cost_study, bg='white') \
            .place(x=20, y=110, width=180)
        tk.Button(cost_window, text='Cancel', command=cost_window.destroy, bg='white') \
            .place(x=220, y=110, width=90)

    @solver_feedback.errors_shown('Optimisation')
    @solver_feedback.one_search
    def run_cost_study(self, cost_factors):
        self.run_button.config(state=tk.DISABLED)
        self.cost_study_button.config(state=tk.DISABLED)
        self._opt_actual_running_time.config(text='Cost optimization started ' + datetime.datetime.now().strftime("%H:%M:%S"))
        self._opt_actual_running_time.update()
        t_start = time.time()
        self._opt_results, self._opt_runned = (), False
        solver_feedback.show_optimised_confidence(self, op.semi_analytical, [])
        self.pso_parameters = (self._new_swarm_size.get(), self._new_omega.get(), self._new_phip.get(),
                               self._new_phig.get(),
                               self._new_maxiter.get(), self._new_minstep.get(), self._new_minfunc.get())

        try:
            self._opt_results = self._run_optimizer_with_weld_bias(
                self._get_weld_bias_for_optimization(),
                cost_factors=cost_factors,
            )
            self._show_cost_study_result(cost_factors, t_start)
        finally:
            self.run_button.config(state=tk.NORMAL)
            self.cost_study_button.config(state=tk.NORMAL)

    def _show_cost_study_result(self, cost_factors, t_start):
        if self._opt_results is None or len(self._opt_results) == 0 or self._opt_results[0] is None:
            messagebox.showinfo(title='Nothing found', message='No cost optimum found. Modify input.\n')
            self._opt_actual_running_time.config(text='Cost optimization finished without result')
            return

        elapsed_seconds = time.time() - t_start
        self._opt_actual_running_time.config(text='Actual running time: \n'
                                                  + str(round(elapsed_seconds / 60, 4)) + ' min')
        self._opt_actual_running_time.update()
        self._opt_runned = True

        result_x = self._result_x_from_structure(self._opt_results[0])
        result_weight = op.calc_weight(result_x)
        result_weld = op.calc_weld_objective(
            result_x,
            stiffener_type=self._stiffener_type_from_structure(self._opt_results[0]),
            include_web_to_flange=self._new_include_builtup_weld.get(),
            weld_metric=self._get_weld_metric_for_optimization(),
        )
        result_cost = cost_factors['steel'] * result_weight + cost_factors['weld'] * result_weld
        steel_cost = cost_factors['steel'] * result_weight
        weld_cost = cost_factors['weld'] * result_weld

        text = (
            'Cost optimization result | Cost: ' + str(round(result_cost, 2))
            + ' | Weight: ' + str(round(result_weight, 1)) + ' kg'
            + ' | ' + self._get_weld_metric_text() + ': ' + str(round(result_weld, 3))
            + ' ' + self._get_weld_metric_unit()
        )
        self._result_label.config(text='\n'.join([text] + self._return_notes()))

        self._new_opt_spacing.set(round(self._opt_results[0].Plate.get_s(), 5))
        self._new_opt_pl_thk.set(round(self._opt_results[0].Plate.get_pl_thk(), 5))
        if self._opt_results[0].Stiffener is not None:
            self._new_opt_web_h.set(round(self._opt_results[0].Stiffener.get_web_h(), 5))
            self._new_opt_web_thk.set(round(self._opt_results[0].Stiffener.get_web_thk(), 5))
            self._new_opt_fl_w.set(round(self._opt_results[0].Stiffener.get_fl_w(), 5))
            self._new_opt_fl_thk.set(round(self._opt_results[0].Stiffener.get_fl_thk(), 5))
        self.draw_properties()
        self._show_confidence()
        report = self._build_cost_study_report(
            cost_factors=cost_factors,
            result_x=result_x,
            result_weight=result_weight,
            result_weld=result_weld,
            steel_cost=steel_cost,
            weld_cost=weld_cost,
            result_cost=result_cost,
            elapsed_seconds=elapsed_seconds,
        )
        self._last_cost_study_report = report
        self._last_study_type = 'cost'
        self._show_cost_study_report(report)

    def _build_cost_study_report(self, cost_factors, result_x, result_weight, result_weld,
                                 steel_cost, weld_cost, result_cost, elapsed_seconds):
        seconds, combinations = self.get_running_time()
        count_label = self._get_optimizer_count_label()
        return {
            'title': 'Cost study report',
            'summary': [
                ('Total cost', self._format_study_value(result_cost, 3)),
                ('Steel contribution', self._format_study_value(steel_cost, 3)),
                ('Weld contribution', self._format_study_value(weld_cost, 3)),
                ('Steel cost per kg', self._format_study_value(cost_factors['steel'], 3)),
                ('Weld cost per ' + self._get_weld_metric_unit(), self._format_study_value(cost_factors['weld'], 3)),
                ('Weight [kg]', self._format_study_value(result_weight, 3)),
                (self._get_weld_metric_text().title() + ' [' + self._get_weld_metric_unit() + ']',
                 self._format_study_value(result_weld, 3)),
                ('Weld bias', self._format_study_value(self._get_weld_bias_for_optimization(), 2)),
                ('Weld metric', self._get_weld_metric_text()),
                ('Built-up weld included', str(bool(self._new_include_builtup_weld.get()))),
                ('Algorithm', self._new_algorithm.get()),
                (count_label, self._format_study_value(combinations, 0)),
                ('Elapsed [s]', self._format_study_value(elapsed_seconds, 2)),
                self._confidence_row(self._opt_results[0]),
                *self._not_checked_rows(self._opt_results[0]),
            ],
            'geometry': [
                ('Spacing [mm]', self._format_study_value(result_x[0] * 1000, 2)),
                ('Plate thickness [mm]', self._format_study_value(result_x[1] * 1000, 2)),
                ('Web height [mm]', self._format_study_value(result_x[2] * 1000, 2)),
                ('Web thickness [mm]', self._format_study_value(result_x[3] * 1000, 2)),
                ('Flange width [mm]', self._format_study_value(result_x[4] * 1000, 2)),
                ('Flange thickness [mm]', self._format_study_value(result_x[5] * 1000, 2)),
                ('Span [m]', self._format_study_value(result_x[6], 3)),
                ('Girder length [m]', self._format_study_value(result_x[7], 3)),
            ],
            'field_size': [
                ('Panel field span used [m]', self._format_study_value(result_x[6], 3)),
                ('Panel field length used [m]', self._format_study_value(result_x[7], 3)),
                ('Design pressure used [kPa]', self._format_study_value(self._new_design_pressure.get() * 1000, 3)),
                ('Pressure side used', self._new_pressure_side.get()),
            ],
        }

    def _show_cost_study_report(self, report):
        result_window = tk.Toplevel(self._frame)
        result_window.title(report.get('title', 'Cost study report'))
        result_window.geometry('1180x620')

        tk.Label(
            result_window,
            text='Cost optimization report',
            font='Verdana 12 bold',
        ).pack(side=tk.TOP, anchor='w', padx=10, pady=(10, 4))

        tk.Label(
            result_window,
            text='Objective = steel cost per kg * weight + weld cost per '
                 + self._get_weld_metric_unit() + ' * ' + self._get_weld_metric_text() + '.',
            font='Verdana 8',
            wraplength=1140,
            justify=tk.LEFT,
        ).pack(side=tk.TOP, anchor='w', padx=10, pady=(0, 8))

        table_frame = tk.Frame(result_window)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=5)

        columns = ('item', 'value')
        summary_tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=14)
        geometry_tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=14)
        field_size_tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=14)

        for tree, heading in (
                (summary_tree, 'Cost and run data'),
                (geometry_tree, 'Optimized geometry'),
                (field_size_tree, 'Optimization field size')):
            tree.heading('item', text=heading)
            tree.heading('value', text='Value')
            tree.column('item', width=250, anchor=tk.W)
            tree.column('value', width=130, anchor=tk.CENTER)

        for item, value in report.get('summary', []):
            summary_tree.insert('', tk.END, values=(item, value))
        for item, value in report.get('geometry', []):
            geometry_tree.insert('', tk.END, values=(item, value))
        for item, value in report.get('field_size', []):
            field_size_tree.insert('', tk.END, values=(item, value))

        summary_tree.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        geometry_tree.grid(row=0, column=1, sticky='nsew', padx=8)
        field_size_tree.grid(row=0, column=2, sticky='nsew', padx=(8, 0))
        table_frame.columnconfigure(0, weight=1)
        table_frame.columnconfigure(1, weight=1)
        table_frame.columnconfigure(2, weight=1)
        table_frame.rowconfigure(0, weight=1)

    def _result_x_from_structure(self, structure_obj):
        result = [
            structure_obj.Plate.get_s(),
            structure_obj.Plate.get_pl_thk(),
            0.0 if structure_obj.Stiffener is None else structure_obj.Stiffener.get_web_h(),
            0.0 if structure_obj.Stiffener is None else structure_obj.Stiffener.get_web_thk(),
            0.0 if structure_obj.Stiffener is None else structure_obj.Stiffener.get_fl_w(),
            0.0 if structure_obj.Stiffener is None else structure_obj.Stiffener.get_fl_thk(),
            self._new_span.get(),
            self._new_width_lg.get(),
        ]
        if structure_obj.Girder is not None:
            result.extend([
                structure_obj.Girder.get_web_h(),
                structure_obj.Girder.get_web_thk(),
                structure_obj.Girder.get_fl_w(),
                structure_obj.Girder.get_fl_thk(),
            ])
        return result

    def _stiffener_type_from_structure(self, structure_obj):
        try:
            if structure_obj.Stiffener is not None:
                return structure_obj.Stiffener.get_stiffener_type()
        except Exception:
            pass
        return 'T'

    @solver_feedback.errors_shown('Optimisation')
    @solver_feedback.one_search
    def run_optimizaion(self):
        '''
        function for button
        :return:
        '''

        self.run_button.config(bg='white')
        self.run_button.config(fg='red')
        self.run_button.config(text='RUNNING OPTIMIZATION')
        self.run_button.config(relief="sunken")
        self._opt_actual_running_time.config(text='Run started ' + datetime.datetime.now().strftime("%H:%M:%S"))
        self._opt_actual_running_time.update()
        t_start = time.time()
        self._opt_results, self._opt_runned = (), False
        solver_feedback.show_optimised_confidence(self, op.semi_analytical, [])
        self.pso_parameters = (self._new_swarm_size.get(), self._new_omega.get(), self._new_phip.get(),
                               self._new_phig.get(),
                               self._new_maxiter.get(), self._new_minstep.get(), self._new_minfunc.get())

        self._opt_results = self._run_optimizer_with_weld_bias(self._get_weld_bias_for_optimization())

        if self._opt_results is not None and self._opt_results[0] is not None:
            self._opt_actual_running_time.config(text='Actual running time: \n'
                                                      + str(round((time.time() - t_start) / 60, 4)) + ' min')
            self._opt_actual_running_time.update()
            self._opt_runned = True
            if self._opt_results[0].Stiffener is not None:
                text = 'Optimization result | Spacing: ' + str(round(self._opt_results[0].Plate.get_s(), 10) * 1000) + \
                       ' Plate thickness: ' + str(round(self._opt_results[0].Plate.get_pl_thk() * 1000, 10)) + \
                       ' Stiffener - T' + str(round(self._opt_results[0].Stiffener.get_web_h() * 1000, 10)) + 'x' \
                       + str(round(self._opt_results[0].Stiffener.get_web_thk() * 1000, 10)) + \
                       '+' + str(round(self._opt_results[0].Stiffener.get_fl_w() * 1000, 10)) + 'x' \
                       + str(round(self._opt_results[0].Stiffener.get_fl_thk() * 1000, 10))
            else:
                text = 'Optimization result | Spacing: ' + str(round(self._opt_results[0].Plate.get_s(), 10) * 1000) + \
                       ' Plate thickness: ' + str(round(self._opt_results[0].Plate.get_pl_thk() * 1000, 10))

            if self._opt_results[0].Girder is not None:
                text += ' Girder - ' + self._opt_results[0].Girder.get_stiffener_type() + \
                        str(round(self._opt_results[0].Girder.get_web_h() * 1000, 10)) + 'x' + \
                        str(round(self._opt_results[0].Girder.get_web_thk() * 1000, 10)) + '+' + \
                        str(round(self._opt_results[0].Girder.get_fl_w() * 1000, 10)) + 'x' + \
                        str(round(self._opt_results[0].Girder.get_fl_thk() * 1000, 10))

            result_x = self._result_x_from_structure(self._opt_results[0])

            try:
                result_weight = op.calc_weight(result_x)
                text += ' | Weight: ' + str(round(result_weight, 1)) + ' kg'
            except Exception:
                pass

            # Only show weld consumables when the weld objective is active.
            # This mirrors optimize.py, where weld_bias == 0.0 shall avoid weld calculations.
            if self._get_weld_bias_for_optimization() > 0.0:
                try:
                    result_weld_value = op.calc_weld_objective(
                        result_x,
                        stiffener_type=self._stiffener_type_from_structure(self._opt_results[0]),
                        include_web_to_flange=self._new_include_builtup_weld.get(),
                        weld_metric=self._get_weld_metric_for_optimization(),
                    )
                    text += (
                        ' | Est. ' + self._get_weld_metric_text() + ': '
                        + str(round(result_weld_value, 3))
                        + ' ' + self._get_weld_metric_unit()
                    )
                except Exception:
                    pass

            self._result_label.config(text='\n'.join([text] + self._return_notes()))

            self._new_opt_spacing.set(round(self._opt_results[0].Plate.get_s(), 5))
            self._new_opt_pl_thk.set(round(self._opt_results[0].Plate.get_pl_thk(), 5))
            if self._opt_results[0].Stiffener is not None:
                self._new_opt_web_h.set(round(self._opt_results[0].Stiffener.get_web_h(), 5))
                self._new_opt_web_thk.set(round(self._opt_results[0].Stiffener.get_web_thk(), 5))
                self._new_opt_fl_w.set(round(self._opt_results[0].Stiffener.get_fl_w(), 5))
                self._new_opt_fl_thk.set(round(self._opt_results[0].Stiffener.get_fl_thk(), 5))
            if self._opt_results[0].Girder is not None:
                self._new_opt_girder_web_h.set(round(self._opt_results[0].Girder.get_web_h(), 5))
                self._new_opt_girder_web_thk.set(round(self._opt_results[0].Girder.get_web_thk(), 5))
                self._new_opt_girder_fl_w.set(round(self._opt_results[0].Girder.get_fl_w(), 5))
                self._new_opt_girder_fl_thk.set(round(self._opt_results[0].Girder.get_fl_thk(), 5))
            self.draw_properties()
            self._show_confidence()
        else:
            messagebox.showinfo(title='Nothing found', message='No better alternatives found. Modify input.\n'
                                                               'There may be no alternative that is acceptable.\n')

        self.run_button.config(bg='green')
        self.run_button.config(fg='yellow')  # one_search gives back the text

    def _return_notes(self):
        '''What the user must know before the result is returned to the line.'''
        app = getattr(self, 'app', None)
        if app is None:
            return []
        return solver_feedback.return_changes(
            self._opt_results[0], line_structure.structure(app._line_to_struc[app._active_line]),
            pressure=self._new_design_pressure.get(), line_pressure=self._lateral_pressure)

    def _not_checked_rows(self, structure):
        '''Rows for the study reports on chosen checks that were not run.'''
        lines = solver_feedback.not_checked_lines([('', structure)])
        return [('WARNING', ' '.join(lines))] if lines else []

    def _confidence_row(self, structure):
        '''(name, text) on the confidence of the buckling usage factor, for the study reports.'''
        if not self._new_check_buckling_semi_analytical.get():
            return 'Buckling confidence', 'SemiAnalytical not used'
        # The optimiser windows hold the pressure in MPa.
        lines = solver_feedback.confidence_lines(*solver_feedback.panel_low_confidence(
            op.semi_analytical, copy.deepcopy(structure), self._new_design_pressure.get() * 1000))
        return 'Buckling confidence', ' '.join(lines) if lines else 'not low'

    def _show_confidence(self):
        '''Low confidence of the chosen panel, next to the result.'''
        panels, not_checked = [], ''
        if self._opt_results and self._opt_results[0] is not None:
            not_checked = '\n'.join(solver_feedback.not_checked_lines([('', self._opt_results[0])]))
            if self._new_check_buckling_semi_analytical.get():
                # The optimiser windows hold the pressure in MPa.
                panels = [('', copy.deepcopy(self._opt_results[0]), self._new_design_pressure.get() * 1000)]
        return solver_feedback.show_optimised_confidence(
            self, op.semi_analytical, panels, **({'not_checked': not_checked} if not_checked else {}), in_=self._result_label, relx=0, rely=1.0, anchor='nw', width=780)

    def _get_weld_study_bias_values(self):
        try:
            delta = float(self._new_weld_study_delta.get())
        except Exception:
            raise ValueError('Weight/weld study delta must be a number between 0 and 1.')

        if delta <= 0.0 or delta > 1.0:
            raise ValueError('Weight/weld study delta must be larger than 0 and no larger than 1.')

        values = []
        value = 0.0
        while value <= 1.0 + 1e-12:
            values.append(round(min(value, 1.0), 10))
            value += delta

        if values[-1] < 1.0:
            values.append(1.0)

        return values

    def _summarize_weight_weld_study_result(self, weld_bias, opt_results, elapsed_seconds):
        row = {
            'bias': weld_bias,
            'weight': None,
            'weld': None,
            'weld_heading': 'Weld [' + self._get_weld_metric_unit() + ']',
            'weld_axis_label': self._get_weld_metric_text().title() + ' [' + self._get_weld_metric_unit() + ']',
            'spacing': None,
            'plate_thk': None,
            'web_h': None,
            'web_thk': None,
            'fl_w': None,
            'fl_thk': None,
            'elapsed': elapsed_seconds,
            'status': 'No result',
        }

        if opt_results is None or len(opt_results) == 0 or opt_results[0] is None:
            return row

        structure_obj = opt_results[0]
        result_x = self._result_x_from_structure(structure_obj)

        try:
            row['weight'] = op.calc_weight(result_x)
        except Exception:
            row['weight'] = None

        try:
            row['weld'] = op.calc_weld_objective(
                result_x,
                stiffener_type=self._stiffener_type_from_structure(structure_obj),
                include_web_to_flange=self._new_include_builtup_weld.get(),
                weld_metric=self._get_weld_metric_for_optimization(),
            )
        except Exception:
            row['weld'] = None

        row['spacing'] = result_x[0] * 1000
        row['plate_thk'] = result_x[1] * 1000
        row['web_h'] = result_x[2] * 1000
        row['web_thk'] = result_x[3] * 1000
        row['fl_w'] = result_x[4] * 1000
        row['fl_thk'] = result_x[5] * 1000
        confidence = self._confidence_row(structure_obj)[1]
        row['status'] = 'OK, LOW CONFIDENCE' if confidence.startswith('LOW CONFIDENCE') else 'OK'
        not_checked = [check for check, _ in getattr(structure_obj, 'not_checked', ())]
        if not_checked:
            row['status'] += ', NOT checked: ' + ', '.join(not_checked)
        row['confidence'] = confidence
        return row

    def _format_study_value(self, value, decimals=3):
        if value is None:
            return '-'
        try:
            return str(round(float(value), decimals))
        except Exception:
            return str(value)

    def _show_weight_weld_study_results(self, rows):
        result_window = tk.Toplevel(self._frame)
        result_window.title('Weight/weld study')
        result_window.geometry('1180x720')

        table_frame = tk.Frame(result_window)
        table_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=10)

        columns = (
            'bias', 'weight', 'weld', 'spacing', 'plate_thk', 'web_h',
            'web_thk', 'fl_w', 'fl_thk', 'elapsed', 'status'
        )
        weld_heading = rows[0].get('weld_heading', 'Weld [kg]') if len(rows) > 0 else 'Weld [kg]'
        weld_axis_label = rows[0].get('weld_axis_label', 'Weld consumables [kg]') if len(rows) > 0 \
            else 'Weld consumables [kg]'
        headings = {
            'bias': 'Bias',
            'weight': 'Weight [kg]',
            'weld': weld_heading,
            'spacing': 's [mm]',
            'plate_thk': 'pl [mm]',
            'web_h': 'web h [mm]',
            'web_thk': 'web t [mm]',
            'fl_w': 'fl w [mm]',
            'fl_thk': 'fl t [mm]',
            'elapsed': 'Time [s]',
            'status': 'Status',
        }

        tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=12)
        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=tree.yview)
        x_scroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        for column in columns:
            tree.heading(column, text=headings[column])
            tree.column(column, width=95 if column not in ('status', 'weight', 'weld') else 115, anchor=tk.CENTER)
        if any('NOT checked' in row['status'] for row in rows):
            tree.column('status', width=320)

        for row in rows:
            tree.insert(
                '',
                tk.END,
                values=(
                    self._format_study_value(row['bias'], 2),
                    self._format_study_value(row['weight'], 1),
                    self._format_study_value(row['weld'], 3),
                    self._format_study_value(row['spacing'], 1),
                    self._format_study_value(row['plate_thk'], 1),
                    self._format_study_value(row['web_h'], 1),
                    self._format_study_value(row['web_thk'], 1),
                    self._format_study_value(row['fl_w'], 1),
                    self._format_study_value(row['fl_thk'], 1),
                    self._format_study_value(row['elapsed'], 2),
                    row['status'],
                ),
            )

        tree.grid(row=0, column=0, sticky='nsew')
        y_scroll.grid(row=0, column=1, sticky='ns')
        x_scroll.grid(row=1, column=0, sticky='ew')
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure

            plot_rows = [row for row in rows if row['status'] == 'OK' or row['status'].startswith('OK, NOT checked')]
            if len(plot_rows) == 0:
                return

            figure = Figure(figsize=(10.5, 3.5), dpi=100)
            weight_axis = figure.add_subplot(111)
            weld_axis = weight_axis.twinx()

            biases = [row['bias'] for row in plot_rows]
            weights = [row['weight'] for row in plot_rows]
            welds = [row['weld'] for row in plot_rows]

            weight_axis.plot(biases, weights, marker='o', color='tab:blue', label='Weight')
            weld_axis.plot(biases, welds, marker='s', color='tab:red', label='Weld')
            weight_axis.set_xlabel('Weld bias')
            weight_axis.set_ylabel('Weight [kg]', color='tab:blue')
            weld_axis.set_ylabel(weld_axis_label, color='tab:red')
            weight_axis.grid(True, alpha=0.3)
            figure.tight_layout()

            canvas = FigureCanvasTkAgg(figure, master=result_window)
            canvas.draw()
            canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        except Exception as err:
            tk.Label(
                result_window,
                text='Plot unavailable: ' + str(err),
                fg='red',
            ).pack(side=tk.TOP, padx=10, pady=(0, 10))

    @solver_feedback.errors_shown('Optimisation')
    @solver_feedback.one_search
    def run_weight_weld_study(self):
        self.pso_parameters = (self._new_swarm_size.get(), self._new_omega.get(), self._new_phip.get(),
                               self._new_phig.get(),
                               self._new_maxiter.get(), self._new_minstep.get(), self._new_minfunc.get())

        try:
            bias_values = self._get_weld_study_bias_values()
        except ValueError as err:
            messagebox.showerror(title='Weight/weld study', message=str(err))
            return

        seconds, combinations = self.get_running_time()
        estimated_minutes = max(round((seconds * len(bias_values)) / 60, 2), 0.1)
        count_label = self._get_optimizer_count_label().replace('Estimated ', '').lower()

        proceed = messagebox.askyesno(
            title='Weight/weld study',
            message='This will run ' + str(len(bias_values)) + ' optimizer runs over the current slider range.\n'
                    + 'Each run uses about ' + str(int(combinations)) + ' ' + count_label + '.\n'
                    + 'Estimated total time: about ' + str(estimated_minutes) + ' min.\n\n'
                    + 'Continue?'
        )
        if not proceed:
            return

        original_bias = self._get_weld_bias_for_optimization()
        rows = []

        self.weight_weld_study_button.config(state=tk.DISABLED)
        self.run_button.config(state=tk.DISABLED)

        try:
            for idx, weld_bias in enumerate(bias_values, start=1):
                self._new_weld_bias.set(weld_bias)
                self._opt_actual_running_time.config(
                    text='Weight/weld study: ' + str(idx) + '/' + str(len(bias_values))
                         + ' | bias ' + str(round(weld_bias, 2))
                )
                self._opt_actual_running_time.update()
                self._frame.update_idletasks()

                t_start = time.time()
                opt_results = self._run_optimizer_with_weld_bias(weld_bias)
                rows.append(
                    self._summarize_weight_weld_study_result(
                        weld_bias,
                        opt_results,
                        time.time() - t_start,
                    )
                )

            self._last_weight_weld_study_rows = list(rows)
            self._last_study_type = 'weight_weld'
            self._show_weight_weld_study_results(rows)
            self._opt_actual_running_time.config(text='Weight/weld study finished')
        finally:
            self._new_weld_bias.set(original_bias)
            self.weight_weld_study_button.config(state=tk.NORMAL)
            self.run_button.config(state=tk.NORMAL)
            self._opt_actual_running_time.update()

    def show_previous_weight_weld_study(self):
        if self._last_study_type == 'cost' and self._last_cost_study_report:
            self._show_cost_study_report(self._last_cost_study_report)
            return

        if self._last_study_type == 'weight_weld' and self._last_weight_weld_study_rows:
            self._show_weight_weld_study_results(self._last_weight_weld_study_rows)
            return

        if self._last_cost_study_report:
            self._show_cost_study_report(self._last_cost_study_report)
            return

        if self._last_weight_weld_study_rows:
            self._show_weight_weld_study_results(self._last_weight_weld_study_rows)
            return

        if not self._last_weight_weld_study_rows:
            messagebox.showinfo(
                title='Previous study',
                message='No previous study is available. Run a weight/weld or cost study first.',
            )
            return

    def _count_steps(self, lower, upper, delta):
        """
        Fast count equivalent to np.arange(lower, upper + delta, delta),
        without actually creating the array.

        Inputs are already in SI units.
        """
        try:
            lower = float(lower)
            upper = float(upper)
            delta = float(delta)
        except Exception:
            return 1

        if upper < lower:
            return 0

        if delta <= 0:
            return 1 if abs(upper - lower) < 1e-12 else 0

        if abs(upper - lower) < 1e-12:
            return 1

        values = np.arange(lower, upper + delta, delta)
        return int(np.count_nonzero(values <= upper + abs(delta) * 1e-9))

    def _count_girder_iteration_combinations(self, lower, upper, deltas):
        if not getattr(self, '_has_girder', False):
            return 1

        return (
                self._count_steps(lower[8], upper[8], deltas[6])
                * self._count_steps(lower[9], upper[9], deltas[7])
                * self._count_steps(lower[10], upper[10], deltas[8])
                * self._count_steps(lower[11], upper[11], deltas[9])
        )

    def get_running_time(self):
        """
        Estimate running time without generating all combinations.

        This must stay lightweight because it is called from GUI callbacks.
        """
        try:
            algorithm = self._new_algorithm.get()
        except TclError:
            return 0, 0

        if algorithm in ['random', 'random_no_delta', 'scipy_de']:
            try:
                number_of_combinations = int(self._new_algorithm_random_trials.get())
                return (
                    int(number_of_combinations * self.running_time_per_item['RP']),
                    number_of_combinations,
                )
            except TclError:
                return 0, 0

        try:
            lower = self.get_lower_bounds()
            upper = self.get_upper_bounds()
            deltas = self.get_deltas()
        except TclError:
            return 0, 0
        except Exception:
            return 0, 0

        if getattr(self, '_is_unstiffened_plate', False):
            number_of_combinations = (
                    self._count_steps(lower[0], upper[0], deltas[0])
                    * self._count_steps(lower[1], upper[1], deltas[1])
            )

        # If predefined stiffeners are used, only spacing and plate thickness
        # are iterated in any_get_all_combs(), multiplied by number of sections.
        elif self._predefined_stiffener_iter is not None:
            n_spacing = self._count_steps(lower[0], upper[0], deltas[0])
            n_plate = self._count_steps(lower[1], upper[1], deltas[1])
            n_predef = len(self._predefined_stiffener_iter)
            number_of_combinations = n_spacing * n_plate * n_predef

        else:
            n_spacing = self._count_steps(lower[0], upper[0], deltas[0])
            n_plate = self._count_steps(lower[1], upper[1], deltas[1])
            n_web_h = self._count_steps(lower[2], upper[2], deltas[2])
            n_web_thk = self._count_steps(lower[3], upper[3], deltas[3])
            n_fl_w = self._count_steps(lower[4], upper[4], deltas[4])
            n_fl_thk = self._count_steps(lower[5], upper[5], deltas[5])

            number_of_combinations = (
                    n_spacing
                    * n_plate
                    * n_web_h
                    * n_web_thk
                    * n_fl_w
                    * n_fl_thk
            )
            number_of_combinations *= self._count_girder_iteration_combinations(lower, upper, deltas)

        seconds = number_of_combinations * self.running_time_per_item['RP']
        try:
            weld_bias = self._get_weld_bias_for_optimization()
            weight_filter_is_off = not bool(self._new_use_weight_filter.get())
            objective_disables_filter = 0.0 < weld_bias < 1.0
            if weight_filter_is_off or objective_disables_filter:
                seconds *= self.running_time_no_filter_factor
        except Exception:
            pass

        return int(seconds), int(number_of_combinations)

    def _get_optimizer_count_label(self):
        try:
            if self._new_algorithm.get() == 'scipy_de':
                return 'Estimated max evaluations'
        except Exception:
            pass
        return 'Estimated combinations'

    def get_deltas(self):
        '''
        Return a numpy array of the deltas.
        :return:
        '''
        deltas = [float(self._new_delta_spacing.get()) / 1000, float(self._new_delta_pl_thk.get()) / 1000,
                  float(self._new_delta_web_h.get()) / 1000, float(self._new_delta_web_thk.get()) / 1000,
                  float(self._new_delta_fl_w.get()) / 1000, float(self._new_delta_fl_thk.get()) / 1000]
        if getattr(self, '_has_girder', False):
            deltas.extend([float(self._new_delta_girder_web_h.get()) / 1000,
                           float(self._new_delta_girder_web_thk.get()) / 1000,
                           float(self._new_delta_girder_fl_w.get()) / 1000,
                           float(self._new_delta_girder_fl_thk.get()) / 1000])
        return np.array(deltas)

    @solver_feedback.estimate_after_search
    def update_running_time(self, *args):
        """
        Estimate the running time of the algorithm.

        This is called through schedule_running_time_update(), not directly
        from every keypress.
        """
        self._running_time_after_id = None

        try:
            seconds, number_of_combinations = self.get_running_time()
            weld_bias = self._get_weld_bias_for_optimization()
            warning_text = ''

            if 0.0 < weld_bias < 1.0:
                warning_text = '\nWARNING: mixed weight/weld combination disables the initial filter.\n' \
                               'Estimate uses no-filter runtime.'
            elif not bool(self._new_use_weight_filter.get()):
                warning_text = '\nWARNING: weight filter is off.\nEstimate uses no-filter runtime.'
            elif weld_bias >= 1.0:
                warning_text = '\nPure weld objective: initial filter uses ' + self._get_weld_metric_text() + '.'

            count_label = self._get_optimizer_count_label().replace('Estimated ', '').lower()
            self._runnig_time_label.config(
                text=str(int(number_of_combinations)) + ' ' + count_label + '\n(about '
                     + str(max(round(seconds / 60, 2), 0.1))
                     + ' min.)'
                     + warning_text
            )

        except (ZeroDivisionError, TclError):
            pass
        except Exception:
            pass

        self._ensure_single_buckling_check()

    def get_upper_bounds(self):
        '''
        Return an numpy array of upper bounds.
        :return:
        '''
        upper = [self._new_spacing_upper.get() / 1000, self._new_pl_thk_upper.get() / 1000,
                 self._new_web_h_upper.get() / 1000, self._new_web_thk_upper.get() / 1000,
                 self._new_fl_w_upper.get() / 1000, self._new_fl_thk_upper.get() / 1000,
                 self._new_span.get(), self._new_width_lg.get()]
        if getattr(self, '_has_girder', False):
            upper.extend([self._new_girder_web_h_upper.get() / 1000,
                          self._new_girder_web_thk_upper.get() / 1000,
                          self._new_girder_fl_w_upper.get() / 1000,
                          self._new_girder_fl_thk_upper.get() / 1000])
        return np.array(upper)

    def get_lower_bounds(self):
        '''
        Return an numpy array of lower bounds.
        :return:
        '''
        lower = [self._new_spacing_lower.get() / 1000, self._new_pl_thk_lower.get() / 1000,
                 self._new_web_h_lower.get() / 1000, self._new_web_thk_lower.get() / 1000,
                 self._new_fl_w_lower.get() / 1000, self._new_fl_thk_lower.get() / 1000,
                 self._new_span.get(), self._new_width_lg.get()]
        if getattr(self, '_has_girder', False):
            lower.extend([self._new_girder_web_h_lower.get() / 1000,
                          self._new_girder_web_thk_lower.get() / 1000,
                          self._new_girder_fl_w_lower.get() / 1000,
                          self._new_girder_fl_thk_lower.get() / 1000])
        return np.array(lower)

    def checkered(self, line_distance):
        # vertical lines at an interval of "line_distance" pixel
        for x in range(line_distance, self._canvas_dim[0], line_distance):
            self._canvas_opt.create_line(x, 0, x, self._canvas_dim[0], fill="grey", stipple='gray50')
        # horizontal lines at an interval of "line_distance" pixel
        for y in range(line_distance, self._canvas_dim[1], line_distance):
            self._canvas_opt.create_line(0, y, self._canvas_dim[0], y, fill="grey", stipple='gray50')

    def draw_properties(self):
        '''
        Drawing properties in the canvas.
        :return:
        '''
        self._canvas_opt.delete('all')
        self.checkered(10)
        ctr_x = self._canvas_dim[0] / 2
        ctr_y = self._canvas_dim[1] / 2 + 200
        m = self._draw_scale
        init_color, init_stipple = 'blue', 'gray12'
        opt_color, opt_stippe = 'red', 'gray12'
        self._canvas_opt.create_rectangle(0, 0, self._canvas_dim[0] + 10, 80, fill='white')
        self._canvas_opt.create_line(10, 10, 30, 10, fill=init_color, width=5)
        initial_text = 'Initial    - Pl.: ' + str(self._spacing * 1000) + 'x' + str(self._pl_thk * 1000)
        if self._initial_calc_obj.Stiffener is not None:
            initial_text += ' Stf.: ' + str(self._stf_web_h * 1000) + 'x' + str(self._stf_web_thk * 1000) + '+' + \
                            str(self._fl_w * 1000) + 'x' + str(self._fl_thk * 1000)
        self._canvas_opt.create_text(270, 10, text=initial_text, font='Verdana 8', fill=init_color)
        self._canvas_opt.create_text(120, 30, text='Weight (per Lg width): ' + str(int(self.initial_weight)),
                                     font='Verdana 8', fill=init_color)

        self._canvas_opt.create_rectangle(ctr_x - m * self._spacing / 2, ctr_y, ctr_x + m * self._spacing / 2,
                                          ctr_y - m * self._pl_thk, fill=init_color, stipple=init_stipple)
        self._canvas_opt.create_rectangle(ctr_x - m * self._stf_web_thk / 2, ctr_y - m * self._pl_thk,
                                          ctr_x + m * self._stf_web_thk / 2,
                                          ctr_y - m * (self._stf_web_h + self._pl_thk)
                                          , fill=init_color, stipple=init_stipple)
        if self._initial_calc_obj.Stiffener is None:
            if self._opt_runned and self._opt_results[0] is not None:
                opt_plate = self._opt_results[0].Plate
                self._canvas_opt.create_rectangle(ctr_x - m * opt_plate.get_s() / 2, ctr_y,
                                                  ctr_x + m * opt_plate.get_s() / 2,
                                                  ctr_y - m * opt_plate.get_pl_thk(), fill=opt_color,
                                                  stipple=opt_stippe)
                self._canvas_opt.create_line(10, 50, 30, 50, fill=opt_color, width=5)
                self._canvas_opt.create_text(270, 50, text='Optimized - Pl.: ' + str(
                    round(opt_plate.get_s() * 1000, 1)) + 'x' + str(round(opt_plate.get_pl_thk() * 1000, 1)),
                                             font='Verdana 8', fill=opt_color)
                self._canvas_opt.create_text(120, 70, text='Weight (per Lg width): ' + str(int(op.calc_weight([
                    opt_plate.get_s(), opt_plate.get_pl_thk(), 0, 0, 0, 0, self._new_span.get(),
                    self._new_width_lg.get()]))), font='Verdana 8', fill=opt_color)
            return

        if self._initial_calc_obj.Stiffener.get_stiffener_type() not in ['L', 'L-bulb']:
            self._canvas_opt.create_rectangle(ctr_x - m * self._fl_w / 2, ctr_y - m * (self._pl_thk + self._stf_web_h),
                                              ctr_x + m * self._fl_w / 2,
                                              ctr_y - m * (self._pl_thk + self._stf_web_h + self._fl_thk),
                                              fill=init_color, stipple=init_stipple)
        else:
            self._canvas_opt.create_rectangle(ctr_x - m * self._stf_web_thk / 2,
                                              ctr_y - m * (self._pl_thk + self._stf_web_h),
                                              ctr_x + m * self._fl_w,
                                              ctr_y - m * (self._pl_thk + self._stf_web_h + self._fl_thk),
                                              fill=init_color, stipple=init_stipple)

        if self._opt_runned:

            self._canvas_opt.create_rectangle(ctr_x - m * self._opt_results[0].Stiffener.get_s() / 2, ctr_y,
                                              ctr_x + m * self._opt_results[0].Stiffener.get_s() / 2,
                                              ctr_y - m * self._opt_results[0].Stiffener.get_pl_thk(), fill=opt_color,
                                              stipple=opt_stippe)

            self._canvas_opt.create_rectangle(ctr_x - m * self._opt_results[0].Stiffener.get_web_thk() / 2, ctr_y -
                                              m * self._opt_results[0].Stiffener.get_pl_thk(),
                                              ctr_x + m * self._opt_results[0].Stiffener.get_web_thk() / 2,
                                              ctr_y - m * (self._opt_results[0].Stiffener.get_web_h() +
                                                           self._opt_results[0].Stiffener.get_pl_thk())
                                              , fill=opt_color, stipple=opt_stippe)
            if self._opt_results[0].Stiffener.get_stiffener_type() not in ['L', 'L-bulb']:
                self._canvas_opt.create_rectangle(ctr_x - m * self._opt_results[0].Stiffener.get_fl_w() / 2, ctr_y
                                                  - m * (self._opt_results[0].Stiffener.get_pl_thk() +
                                                         self._opt_results[0].Stiffener.get_web_h()),
                                                  ctr_x + m * self._opt_results[0].Stiffener.get_fl_w() / 2, ctr_y -
                                                  m * (self._opt_results[0].Stiffener.get_pl_thk() + self._opt_results[
                        0].Stiffener.get_web_h() +
                                                       self._opt_results[0].Stiffener.get_fl_thk()),
                                                  fill=opt_color, stipple=opt_stippe)
            else:
                self._canvas_opt.create_rectangle(ctr_x - m * self._opt_results[0].Stiffener.get_web_thk() / 2, ctr_y
                                                  - m * (self._opt_results[0].Stiffener.get_pl_thk() +
                                                         self._opt_results[0].Stiffener.get_web_h()),
                                                  ctr_x + m * self._opt_results[0].Stiffener.get_fl_w(), ctr_y -
                                                  m * (self._opt_results[0].Stiffener.get_pl_thk() + self._opt_results[
                        0].Stiffener.get_web_h() +
                                                       self._opt_results[0].Stiffener.get_fl_thk()),
                                                  fill=opt_color, stipple=opt_stippe)

            self._canvas_opt.create_line(10, 50, 30, 50, fill=opt_color, width=5)
            self._canvas_opt.create_text(270, 50, text='Optimized - Pl.: ' + str(
                round(self._opt_results[0].Stiffener.get_s() * 1000, 1))
                                                       + 'x' + str(
                round(self._opt_results[0].Stiffener.get_pl_thk() * 1000, 1)) +
                                                       ' Stf.: ' + str(
                round(self._opt_results[0].Stiffener.get_web_h() * 1000, 1)) +
                                                       'x' + str(
                round(self._opt_results[0].Stiffener.get_web_thk() * 1000, 1)) + '+' +
                                                       str(round(self._opt_results[0].Stiffener.get_fl_w() * 1000, 1)) +
                                                       'x' + str(
                round(self._opt_results[0].Stiffener.get_fl_thk() * 1000, 1)),
                                         font='Verdana 8', fill=opt_color)
            self._canvas_opt.create_text(120, 70, text='Weight (per Lg width): '
                                                       + str(int(op.calc_weight([self._opt_results[0].Stiffener.get_s(),
                                                                                 self._opt_results[
                                                                                     0].Stiffener.get_pl_thk(),
                                                                                 self._opt_results[
                                                                                     0].Stiffener.get_web_h(),
                                                                                 self._opt_results[
                                                                                     0].Stiffener.get_web_thk(),
                                                                                 self._opt_results[
                                                                                     0].Stiffener.get_fl_w(),
                                                                                 self._opt_results[
                                                                                     0].Stiffener.get_fl_thk(),
                                                                                 self._new_span.get(),
                                                                                 self._new_width_lg.get()]))),
                                         font='Verdana 8', fill=opt_color)

    def save_and_close(self):
        '''
        Save and close
        :return:
        '''
        if getattr(self, '_searching', False):
            return  # a search is running; its result is not there yet

        if __name__ == '__main__':
            self._frame.destroy()
            return

        if not self._opt_results or self._opt_results[0] is None:
            messagebox.showinfo(title='Nothing to return', message='No results to return.')
            return

        if not solver_feedback.may_install(self.app, [self._made_for], self.app._active_line):
            return

        if not self._accepted_with_the_lines_loads():
            return

        record = self._opt_results[0].run_record
        line = self._made_for[0]
        if not solver_feedback.accepts_present_choice(self.app, {line: self._opt_results[0]},
                                                      {line: (record['choice'], record['checks'])}, self._frame):
            return

        try:
            self.app.on_close_opt_window(self._opt_results)
        except (IndexError, TypeError):
            messagebox.showinfo(title='Nothing to return', message='No results to return.')
            return
        self._frame.destroy()

    def _accepted_with_the_lines_loads(self):
        '''
        Return does not change the loads of the line. A panel optimised for another design or slamming pressure is
        checked with the line's own; if it fails, the user chooses whether to install it.
        '''
        record = getattr(self._opt_results[0], 'run_record', None)
        if record is None:
            messagebox.showinfo(title='Nothing to return', message='It is not known what this result was optimised '
                                                                   'for. Run the optimisation again.')
            return False
        run = record['pressure'], record['slamming']
        own = self._lateral_pressure, self._slamming_pressure
        if all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12) for a, b in zip(run, own)):
            return True

        # The accepted panel as it is: with its own dimensions as the candidate, no stress is scaled.
        chosen = self._opt_results[0]
        plate, stiffener, girder = chosen.Plate, chosen.Stiffener, chosen.Girder
        section = [0, 0, 0, 0] if stiffener is None else [stiffener.get_web_h(), stiffener.get_web_thk(),
                                                          stiffener.get_fl_w(), stiffener.get_fl_thk()]
        x = [plate.get_s(), plate.get_pl_thk()] + section + \
            [plate.span, plate.girder_lg if stiffener is None else stiffener.girder_lg]
        if girder is not None:
            x[7] = girder.girder_lg
            x += [girder.get_web_h(), girder.get_web_thk(), girder.get_fl_w(), girder.get_fl_thk()]
        elif stiffener is not None:
            x.append(stiffener.stiffener_type)
        fatigue = None if self._fatigue_object is None else self._fatigue_object.get_fatigue_properties()

        def check(pressure, slamming):
            ml_results = op._flat_ml_results_for_candidate(x, chosen, pressure, record['checks'],
                                                           ml_algo=record['ml_algo'])
            return op.any_constraints_all(x, chosen, pressure, float('inf'), chk=record['checks'], fat_dict=fatigue,
                                          fat_press=record['fat_press'], slamming_press=slamming,
                                          ml_results=ml_results)

        with_line = check(*own)
        if with_line[0]:
            return True
        reason = with_line[1]
        index = {'Section modulus': 1, 'Local stiffener buckling': 2, 'Buckling': 3, 'Minimum plate thickness': 4,
                 'Minimum shear area': 5, 'Fatigue': 6, 'Slamming': 7, 'SemiAnalytical': 8,
                 'Buckling ML-Numeric': 10}.get(reason)
        factors = ''
        if index is not None:
            optimised = check(*run)
            factors = (f': usage factor {solver_feedback.usage_text(with_line[3][index], False)} '
                       f'({solver_feedback.usage_text(optimised[3][index], optimised[0])} with the pressure '
                       f'optimised for)')
        optimised_for = f'{run[0] * 1000:g} kPa'
        line_has = f'{own[0] * 1000:g} kPa'
        if not math.isclose(run[1], own[1], rel_tol=1e-9, abs_tol=1e-12):
            optimised_for += f' and slamming pressure {run[1]:g}'
            line_has += f' and slamming pressure {own[1]:g}'
        return messagebox.askyesno(
            title="Fails with the line's loads",
            message=f'The panel was optimised for {optimised_for}, but Return does not change the loads: the line '
                    f'has {line_has}.\n\nWith the loads of the line it fails the check "{reason}"{factors}.'
                    f'\n\nInstall the panel anyway?',
            parent=self._frame)

    def algorithm_info(self):
        ''' When button is clicked, info is displayed.'''

        messagebox.showinfo(title='Algorith information',
                            message='The algorithms currently included is:\n'
                                    'ANYSMART:  \n'
                                    '           Calculates all alternatives using upper and lower bounds.\n'
                                    '           The step used inside the bounds is defined in deltas.\n'
                                    '           This algoritm uses MULTIPROCESSING and will be faster.\n\n'
                                    'RANDOM:    \n'
                                    '           Uses the same bounds and deltas as in ANYSMART.\n'
                                    '           Number of combinations calculated is defined in "trials",\n'
                                    '           which selects withing the bounds and deltas defined.\n\n'
                                    'RANDOM_NO_BOUNDS:\n'
                                    '           Same as RANDOM, but does not use the defined deltas.\n'
                                    '           The deltas is set to 1 mm for all dimensions/thicknesses.\n\n'
                                    'SCIPY_DE:\n'
                                    '           Uses SciPy differential evolution to sample snapped candidates\n'
                                    '           from the current bounds and deltas.\n'
                                    '           Number of trials is used as the max evaluation budget.\n\n'
                                    'ANYDETAIL:\n'
                                    '           Same as for ANYSMART, but will take some more time and\n'
                                    '           provide a chart of weight development during execution.\n\n'
                                    'PSO - Particle Swarm Search:\n'
                                    '           The information can be found on \n'
                                    '           http://pythonhosted.org/pyswarm/ \n'
                                    '           For further information google it!\n'
                                    '           Parameters:\n'
                                    '           swarmsize : The number of particles in the swarm (Default: 100)\n'
                                    '           omega : Particle velocity scaling factor (Default: 0.5)\n'
                                    '           phip : Scaling factor to search away from the particle’s \n'
                                    '                           best known position (Default: 0.5)\n'
                                    '           phig : Scaling factor to search away from the swarm’s best \n'
                                    '                           known position (Default: 0.5)\n'
                                    '           maxiter : The maximum number of iterations for the swarm \n'
                                    '                           to search (Default: 100)\n'
                                    '           minstep : The minimum stepsize of swarm’s best position \n'
                                    '                           before the search terminates (Default: 1e-8)\n'
                                    '           minfunc : The minimum change of swarm’s best objective value\n'
                                    '                           before the search terminates (Default: 1e-8)\n\n'

                                    '\n'
                                    'All algorithms calculates local scantling and buckling requirements')

    def toggle(self):
        if getattr(self, '_is_unstiffened_plate', False):
            self._predefined_stiffener_iter = None
            return

        if self._toggle_btn.config('relief')[-1] == 'sunken':
            self._toggle_btn.config(relief="raised")
            self._toggle_btn.config(bg='salmon')
            self._ent_spacing_upper.config(bg='white')
            self._ent_spacing_lower.config(bg='white')
            self._ent_delta_spacing.config(bg='white')
            predefined_stiffener_iter = []
        else:
            self._toggle_btn.config(relief="sunken")
            self._toggle_btn.config(bg='salmon')
            self._toggle_btn.config(bg='lightgreen')
            self._ent_spacing_upper.config(bg='lightgreen')
            self._ent_spacing_lower.config(bg='lightgreen')
            self._ent_delta_spacing.config(bg='lightgreen')
            self._ent_pl_thk_upper.config(bg='lightgreen')
            self._ent_pl_thk_lower.config(bg='lightgreen')
            self._ent_delta_pl_thk.config(bg='lightgreen')

            open_files = askopenfilenames(parent=self._frame, title='Choose files to open',
                                          initialdir=self._root_dir)
            # TODO for both stiffeners and girders

            self._initial_calc_obj.Stiffener.t = self._initial_calc_obj.Plate.t
            self._initial_calc_obj.Stiffener.s = self._initial_calc_obj.Plate.spacing
            predefined_stiffener_iter = hlp.helper_read_section_file(files=list(open_files),
                                                                     obj=self._initial_calc_obj.Stiffener)
        if predefined_stiffener_iter == []:
            self._toggle_btn.config(relief="raised")
            self._toggle_btn.config(bg='salmon')
            self._ent_spacing_upper.config(bg='white')
            self._ent_spacing_lower.config(bg='white')
            self._ent_delta_spacing.config(bg='white')
            self._ent_pl_thk_upper.config(bg='white')
            self._ent_pl_thk_lower.config(bg='white')
            self._ent_delta_pl_thk.config(bg='white')
            self._predefined_stiffener_iter = None
        else:
            self._predefined_stiffener_iter = predefined_stiffener_iter
        self.update_running_time()

    def open_example_file(self):
        import os
        if os.path.isfile('sections.csv'):
            os.startfile('sections.csv')
        else:
            os.startfile(self._root_dir + '/' + 'sections.csv')

    def show_calculated(self):
        ''' '''
        pass

    def plot_results(self):
        if len(self._opt_results) != 0:
            op.plot_optimization_results(self._opt_results)

    def write_result_csv(self):
        if len(self._opt_results) != 0:
            print(self._opt_results)


def receive_progress_info():
    '''
    Get progress info from optimization algorithm.
    :return:
    '''
    print('hi')


if __name__ == '__main__':
    root = tk.Tk()
    my_app = CreateOptimizeWindow(master=root)
    root.mainloop()




