#Making reports for the project

from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
import time
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import Spacer
from reportlab.lib.styles import  ParagraphStyle
from PIL import Image
from reportlab.lib.pagesizes import letter, A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm, inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, Paragraph, Table
from time import strftime, gmtime
import os
from matplotlib import pyplot as plt
import matplotlib
cmap_sections = plt.get_cmap('jet')
from reportlab.platypus import SimpleDocTemplate, TableStyle
from reportlab.lib import colors
from matplotlib import colors as matplotlib_colors

try:
    import anystruct.example_data as test
    import anystruct.helper as hlp
    import anystruct.line_structure as line_structure
    from anystruct.semianalytical_design import design_usage_note
    from anystruct import solver_feedback
    from anystruct import cone_unit_fault
except ModuleNotFoundError:
    import ANYstructure.anystruct.example_data as test
    import ANYstructure.anystruct.helper as hlp
    import ANYstructure.anystruct.line_structure as line_structure
    from ANYstructure.anystruct.semianalytical_design import design_usage_note
    from ANYstructure.anystruct import solver_feedback
    from ANYstructure.anystruct import cone_unit_fault


_TEXT_X, _TEXT_FONT, _TEXT_SIZE = 30, 'Helvetica-Oblique', 10
_TEXT_WIDTH = A4[0] - _TEXT_X - 20
_TEXT_TOP, _TEXT_BOTTOM = A4[1] - 40, 20


def wrapped_to_page(text):
    '''The text in parts that are not wider than the page; a text that fits is returned unchanged.'''
    if stringWidth(text, _TEXT_FONT, _TEXT_SIZE) <= _TEXT_WIDTH:
        return [text]
    indent = '    '
    width = _TEXT_WIDTH - stringWidth(indent, _TEXT_FONT, _TEXT_SIZE)
    parts = []
    for part in simpleSplit(text, _TEXT_FONT, _TEXT_SIZE, width):
        while stringWidth(part, _TEXT_FONT, _TEXT_SIZE) > width:  # a word longer than the line
            cut = len(part) - 1
            while cut > 1 and stringWidth(part[:cut], _TEXT_FONT, _TEXT_SIZE) > width:
                cut -= 1
            parts.append(part[:cut])
            part = part[cut:]
        parts.append(part)
    return parts[:1] + [indent + part for part in parts[1:]]


def highest_buckling_utilization(buckling):
    '''Largest prescriptive usage factor, None without any.'''
    return max((value for _, value in solver_feedback.prescriptive_usage_factors(buckling)), default=None)


def semi_analytical_warning_lines(semi_analytical):
    '''Warning lines for a SemiAnalytical result state; none unless the confidence is low.'''
    lines = solver_feedback.confidence_lines(semi_analytical.get('low confidence'),
                                             semi_analytical.get('confidence_reasons', []))
    return [part for line in lines for part in wrapped_to_page(line)]


def create_report(input_data):
    '''
    This class uses the module REPORTLAB to generate a report.
    :param line_obj_dict: 
    :type a dictionary
    :return: 
    '''

    Story = []

    file_name = "Report_current_results.pdf"
    doc = SimpleDocTemplate(file_name, pagesize=letter,
                            rightMargin=72, leftMargin=72,
                            topMargin=72, bottomMargin=18)

    # logo = "canvas_screenshot.gif"
    formatted_time = time.ctime()
    # im = Image(logo, 5 * inch, 4 * inch)
    # Story.append(im)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name='Justify',alignment=TA_LEFT))
    ptext = '<font size=12>%s</font>' % formatted_time
    Story.append(Paragraph(ptext, styles["Normal"]))
    Story.append(Spacer(1, 12))

    # Create return address
    ptext = '<font size=12>%s</font>' % 'The results for the structure is shown here'
    Story.append(Paragraph(ptext, styles["Justify"]))
    Story.append(Spacer(1, 3))
    ptext = '----------------------------------------------------------------------------------------------------------'
    Story.append(Paragraph(ptext, styles["Justify"]))
    Story.append(Spacer(5, 3))

    for line in input_data['lines'].keys():
        struc_obj = input_data['calc_structure'][line]
        fat_obj = input_data['calc_fatigue'][line]
        pressure = input_data['pressures'][line]

        ptext = '<font size=12>' + 'Results for: '+str(line) + '</font>'
        Story.append(Paragraph(ptext, styles["Justify"]))

        ptext = '<font size=10>'+'Plate thickness: '+ str(struc_obj.Plate.get_pl_thk()*1000)+ ' [mm], Stiffener spacing: '+\
                str(struc_obj.get_s()*1000)+' [mm]'+'</font>'
        Story.append(Paragraph(ptext, styles["Justify"]))

        ptext = '<font size=10>'+'Stiffener: '+ str(struc_obj.Stiffener.get_web_h()*1000)+ 'x' + str(struc_obj.Stiffener.get_web_thk()*1000) \
                + ' + ' + str(struc_obj.Stiffener.get_fl_w()*1000)+ 'x' + str(struc_obj.Stiffener.get_fl_thk()*1000)  +'</font>'
        Story.append(Paragraph(ptext, styles["Justify"]))

        ptext = '<font size=10>'+struc_obj.get_report_stresses()+'</font>'
        Story.append(Paragraph(ptext, styles["Justify"]))

        ptext = '<font size=10>'+struc_obj.get_results_for_report()+'</font>'
        Story.append(Paragraph(ptext, styles["Justify"]))

    Story.append(Spacer(2, 3))
    ptext = '<font size=12>END OF RESULTS</font>'
    Story.append(Paragraph(ptext, styles["Justify"]))
    doc.build(Story)

class LetterMaker(object):
    """"""

    def __init__(self, pdf_file, org, seconds, data):

        self.c = canvas.Canvas(pdf_file, pagesize=A4)
        self.styles = getSampleStyleSheet()
        self.width, self.height = A4
        self.organization = org
        self.seconds = seconds
        self.data = data
        self.draw_lines()

    def _begin_text(self, y):
        '''A text object of the line results: lines wrapped to the page width, continued on a new page.'''
        textobject = self.c.beginText()
        textobject.setTextOrigin(_TEXT_X, y)
        textobject.setFont(_TEXT_FONT, _TEXT_SIZE)
        textobject.continued = False
        write = textobject.textLine

        def text_line(text=''):
            for part in wrapped_to_page(text):
                if textobject.getY() < _TEXT_BOTTOM:
                    self.c.drawText(textobject)  # what is written so far, then the same object starts again
                    self.c.showPage()
                    colour = textobject._fillColorObj
                    textobject.__init__(self.c)
                    textobject.setTextOrigin(_TEXT_X, _TEXT_TOP)
                    textobject.setFont(_TEXT_FONT, _TEXT_SIZE)
                    if colour is not None:
                        textobject.setFillColor(colour)
                    textobject.continued = True
                write(part)

        textobject.textLine = text_line
        return textobject

    def createDocument(self):
        """"""
        voffset = 100
        user = os.getlogin()
        time_now = strftime("%a, %d %b %Y %H:%M:%S +0000", gmtime())

        # create return address
        address = """<font size="12"><strong> ANYstructure report generator<br/></strong></font>""" + '<br/>' + \
                  """<font size="12"> User: </font>""" + '<font size="12">' + user + '</font>' + '<br/>' + '<br/>' + \
                  """<font size="12"> Time : </font>""" + '<font size="12">' + time_now + '</font>' + '<br/>'+ \
                  '<br/>'+'<font size="12">' + self.data.project_information + '</font>'
        p = Paragraph(address, self.styles["Normal"])
        # add a logo and size it
        img_file_name = 'ANYstructure_logo.jpg'
        if os.path.isfile('images/' + img_file_name):
            file_path = 'images/' + img_file_name
        else:
            file_path = os.path.dirname(os.path.abspath(__file__)) + '/images/' + img_file_name
        logo = Image(file_path)
        logo.drawHeight = 1 * inch
        logo.drawWidth = 2.5 * inch
        data = [[p, logo]]
        table = Table(data, colWidths=4 * inch)
        table.setStyle([("VALIGN", (0, 0), (0, 0), "TOP")])
        table.wrapOn(self.c, self.width, self.height)
        table.drawOn(self.c, *self.coord(18, 50, mm))

        self.draw_lines()

        ptext = '<font size="12" color = "blue"><strong>' + "Compartments: " + '</strong></font>'
        self.createParagraph(ptext, 10, voffset + 85)
        delta = 0
        h_start = 130
        if self.data.tanks != {}:
            for name, obj in self.data.tanks.items():

                ptext = '<font size="7" color = "black">' + 'Name: '+ name + ', content: ' \
                        + obj.get_content() + '</font>'
                self.createParagraph(ptext, h_start, voffset + 100 + delta)

                delta += 3
                ptext = '<font size="7" color = "black">' + 'Min. elevation: ' + str(obj.get_lowest_elevation()) + \
                        ', Max. elevation: ' + str(obj.get_highest_elevation()) + '</font>'
                self.createParagraph(ptext, h_start, voffset + 100 + delta)

                delta += 3
                ptext = '<font size="7" color = "black">' + 'Applied overpressure: ' + str(obj.get_overpressure()) + \
                        '</font>'
                self.createParagraph(ptext, h_start, voffset + 100 + delta)

                delta += 3
                ptext = '<font size="7" color = "black">'+'(a_stat, a_dyn_loa, a_dyn_bal): ' + \
                        str(obj.get_accelerations()) + '</font>'
                self.createParagraph(ptext, h_start, voffset + 100 + delta)
                delta += 4
            try:
                self.c.drawImage('current_comps.png', 10,50, width=350, height=250)
            except OSError:
                self.c.drawImage('current_comps_NONE.png', 10, 50, width=350, height=250)

        # insert body of letter

        self.c.showPage()
        ptext = '<font size="12" color = "blue"><strong>' + "Results for defined structure: " + '</strong></font>'
        self.createParagraph(ptext, 10, 0)

        result_state = self.data.result_state
        delta = 140 if self.data.buckling_method == 'DNV-RP-C201 - prescriptive' else 180
        vpos = 950

        for line in sorted(self.data.lines.keys()):
            vpos -= delta

            if line in self.data.line_bundles.keys():
                line_bundle = self.data.line_bundles[line]
                if not line_structure.has_cylinder(line_bundle):
                    struc_obj = line_structure.structure(line_bundle)
                    fo = line_structure.fatigue(line_bundle)
                    pressure = self.data.highest_pressures[line]['normal']/1000
                    # Room for the whole block on this page (about 15 lines, and the warnings).
                    warnings = semi_analytical_warning_lines(result_state.get('SemiAnalytical', {}).get(line, {})) \
                        if self.data.buckling_method == 'SemiAnalytical S3/U3' else []
                    girder_note = solver_feedback.girder_note(struc_obj.Girder is not None, self.data.buckling_method)
                    girder_lines = wrapped_to_page(girder_note) if girder_note else []
                    if vpos - 12 * (15 + len(warnings) + len(girder_lines)) < 20:
                        self.c.showPage()
                        vpos = 950 - delta
                    textobject = self._begin_text(vpos)
                    textobject.textLine('*********** '+line+' ***********')
                    for girder_line in girder_lines:
                        textobject.textLine(girder_line)
                    textobject.textLine('Plate thickness: '+ str(struc_obj.Plate.get_pl_thk()*1000)+ ' [mm]          '
                                                                                               'Stiffener spacing: '+
                                        str(struc_obj.Plate.get_s()*1000)+' [mm]'+ '          Span: '+
                                        str(round(struc_obj.Plate.span,4))
                                        + ' [m]')
                    if struc_obj.Stiffener is not None:
                        textobject.textLine('Stiffener: '+ str(struc_obj.Stiffener.get_web_h()*1000)+ 'x' +
                                            str(struc_obj.Stiffener.get_web_thk()*1000)
                                            + ' + ' + str(struc_obj.Stiffener.get_fl_w()*1000)+ 'x' +
                                            str(struc_obj.Stiffener.get_fl_thk()*1000))

                        textobject.textLine('Fixation paramters: kps: = '+str(struc_obj.Plate.get_kps())+ '  kpp = '
                                            + str(struc_obj.Plate.get_kpp())+
                                            ', Bending moment factors km1/km2/km3 (support/field/support)' + ' = '+
                                            str(int(struc_obj.Plate.get_km1()))+'/'+
                                            str(int(struc_obj.Plate.get_km2()))+'/'+
                                            str(int(struc_obj.Plate.get_km3())))
                    textobject.textLine('Defined stresses [MPa]:  sigma_x1 = '+str(struc_obj.Plate.sigma_x1)+
                                        '  sigma_x2 = ' + str(struc_obj.Plate.sigma_x2) +
                                        '  sigma_y1 = '+ str(struc_obj.Plate.sigma_y1) +
                                        '  sigma_y2 = '+ str(struc_obj.Plate.sigma_y2) +
                                        '  tau_xy = ' + str(struc_obj.Plate.tau_xy))
                    textobject.textLine('ULS max pressure for line: '+ str(round(pressure,2)*1000)
                                        + ' []'+'      Pressure applied at: '+struc_obj.overpressure_side)

                    if fo is not None:
                        textobject.textLine('Fatigue pressure [Pa]: '+' p_int:'+' loaded/ballast/part = '
                                            + str(round(result_state['pressure_fls'][line]['p_int']['loaded'],0))
                                            +'/'+str(round(result_state['pressure_fls'][line]['p_int']['ballast'],0))
                                            +'/'+str(round(result_state['pressure_fls'][line]['p_int']['part'],0))
                                            + ' p_ext:'+' loaded/ballast/part = '+
                                            str(round(result_state['pressure_fls'][line]['p_ext']['loaded'],0))
                                            +'/'+str(round(result_state['pressure_fls'][line]['p_ext']['ballast'],0))
                                            +'/'+str(round(result_state['pressure_fls'][line]['p_ext']['part'],0)))
                    else:
                        textobject.textLine(' Fatigue pressure: No pressures defined')

                    textobject.setFillColor('red') if result_state['colors'][line]['section'] == 'red' \
                        else textobject.setFillColor('black')

                    textobject.textLine('Section modulus: '+str(int(min(result_state['section_modulus'][line]['sec_mod'])
                                                                    *1000**3))+ ' [mm3]'+'  Min. section modulus: '+
                                        str(int(result_state['section_modulus'][line]['min_sec_mod']*1000**3))+' [mm3]'+
                                        ' -> ' + 'OK' if int(min(result_state['section_modulus'][line]['sec_mod'])*1000**3) >=
                                                         int(result_state['section_modulus'][line]['min_sec_mod']*1000**3)
                                        else 'Section modulus: '+str(int(min(result_state['section_modulus'][line]['sec_mod'])
                                                                         *1000**3))+ ' [mm3]'+ '  Min. section modulus: '+
                                        str(int(result_state['section_modulus'][line]['min_sec_mod']*1000**3))+' [mm3]'+
                                        ' -> ' + 'NOT OK')
                    textobject.setFillColor('black')
                    textobject.setFillColor('red') if result_state['colors'][line]['thickness'] == 'red' \
                        else textobject.setFillColor('black')
                    textobject.textLine('Min plate thickness:  '+
                                        str(round(result_state['thickness'][line]['min_thk'],2)) + ' [mm] '
                                        ' -> ' +
                                        'OK' if struc_obj.Plate.get_pl_thk()*1000 >=
                                                result_state['thickness'][line]['min_thk'] else
                                        'Min plate thickness:  '+ str(round(
                                            result_state['thickness'][line]['min_thk'],2)) + ' [mm] '
                                        ' -> '+'NOT OK')
                    textobject.setFillColor('black')
                    textobject.setFillColor('red') if result_state['colors'][line]['shear'] == 'red' \
                        else textobject.setFillColor('black')
                    textobject.textLine('Shear area: '+str(int(result_state['shear_area'][line]['shear_area']*1000**2))+' [mm2] '+
                                        '   Min shear area: '+str(int(result_state['shear_area'][line]['min_shear_area']*1000**2))
                                        + ' [mm2] ' +
                                        ' -> ' + 'OK' if result_state['shear_area'][line]['shear_area'] >=
                                                         result_state['shear_area'][line]['min_shear_area']
                                        else 'Shear area: '+str(int(result_state['shear_area'][line]['shear_area']*1000**2))+
                                             ' [mm2] ' +
                                             '   Min shear area: '+str(int(result_state['shear_area'][line]['min_shear_area']*1000**2))
                                             + ' [mm2] ' + ' -> ' + 'NOT OK')
                    textobject.setFillColor('black')
                    if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
                        textobject.setFillColor('red') if result_state['colors'][line]['buckling'] == 'red' \
                            else textobject.setFillColor('black')
                        buc_util = highest_buckling_utilization(result_state['buckling'][line])
                        textobject.textLine('Torsional buckling beta used: ' +
                                            solver_feedback.beta_used_text(result_state['buckling'][line]))
                        textobject.textLine(
                            'Highest buckling utilization DNV-RP-C201: ' +
                            ('not calculated' if buc_util is None else
                             str(round(buc_util, 2)) + ' -> ' + ('OK' if buc_util < 1 else 'NOT OK')))
                    elif self.data.buckling_method == 'SemiAnalytical S3/U3':
                        puls_method = line_structure.plate(line_bundle).get_puls_method()
                        puls_method = 'ultimate' if str(puls_method).lower() in ['2', 'ultimate'] else 'buckling'
                        semi_analytical = result_state.get('SemiAnalytical', {}).get(line, {})
                        semi_analytical_valid = result_state.get('SemiAnalytical valid', {}).get(line, {})
                        semi_analytical_colors = result_state.get('SemiAnalytical colors', {}).get(line, {})
                        acceptance = semi_analytical.get('acceptance', 0.87)

                        textobject.textLine(
                            'SemiAnalytical S3/U3 results using ' + str(puls_method) +
                            ' material-factored utilization with acceptance <= ' + str(round(acceptance, 3))
                        )
                        if semi_analytical_valid.get('valid prediction', None) == 1:
                            mat_fac = semi_analytical.get('material factor', 1.0)
                            buc_raw = semi_analytical.get('buckling UF raw', None)
                            ult_raw = semi_analytical.get('ultimate UF raw', None)
                            buc_text = str(round(semi_analytical.get('buckling UF', float('inf')), 3))
                            ult_text = str(round(semi_analytical.get('ultimate UF', float('inf')), 3))
                            buc_text += design_usage_note(semi_analytical.get('buckling UF', float('inf')), buc_raw, mat_fac)
                            ult_text += design_usage_note(semi_analytical.get('ultimate UF', float('inf')), ult_raw, mat_fac)
                            textobject.setFillColor(
                                'red' if semi_analytical_colors.get('buckling', 'red') == 'red' else 'black'
                            )
                            textobject.textLine(
                                'Buckling SemiAnalytical S3/U3 UF: ' + buc_text
                            )
                            textobject.setFillColor(
                                'red' if semi_analytical_colors.get('ultimate', 'red') == 'red' else 'black'
                            )
                            textobject.textLine(
                                'Ultimate SemiAnalytical S3/U3 UF: ' + ult_text
                            )
                            textobject.setFillColor('black')
                            textobject.textLine('SemiAnalytical UF acceptance limit: <= 1.00')
                            textobject.setFillColor('darkorange')
                            for warning in semi_analytical_warning_lines(semi_analytical):
                                textobject.textLine(warning)
                        else:
                            textobject.setFillColor('red')
                            textobject.textLine(
                                'SemiAnalytical S3/U3 status: ' +
                                semi_analytical_valid.get('valid label', 'invalid/unsupported')
                            )
                        textobject.setFillColor('black')
                    elif self.data.buckling_method == 'ML-Numeric (PULS based)':
                        puls_method = line_structure.plate(line_bundle).get_puls_method()
                        puls_method = 'ultimate' if str(puls_method).lower() in ['2', 'ultimate'] else 'buckling'
                        numeric = result_state.get('ML buckling numeric', {}).get(line, {})
                        numeric_valid = result_state.get('ML buckling numeric valid', {}).get(line, {})
                        numeric_colors = result_state.get('ML buckling numeric colors', {}).get(line, {})

                        textobject.textLine('ML-Numeric results using ' + str(puls_method) + ' utilization')
                        if numeric_valid.get('valid prediction', None) == 1:
                            mat_fac = numeric.get('material factor', 1.0)
                            buc_raw = numeric.get('buckling UF raw', None)
                            ult_raw = numeric.get('ultimate UF raw', None)
                            buc_text = str(round(numeric.get('buckling UF', float('inf')), 3))
                            ult_text = str(round(numeric.get('ultimate UF', float('inf')), 3))
                            if buc_raw is not None:
                                buc_text += ' (' + str(round(buc_raw, 3)) + ' x ' + str(round(mat_fac, 3)) + ')'
                            if ult_raw is not None:
                                ult_text += ' (' + str(round(ult_raw, 3)) + ' x ' + str(round(mat_fac, 3)) + ')'
                            textobject.setFillColor(
                                'red' if numeric_colors.get('buckling', 'red') == 'red' else 'black'
                            )
                            textobject.textLine('Buckling ML-Numeric UF: ' + buc_text)
                            textobject.setFillColor(
                                'red' if numeric_colors.get('ultimate', 'red') == 'red' else 'black'
                            )
                            textobject.textLine('Ultimate ML-Numeric UF: ' + ult_text)
                            textobject.setFillColor('black')
                            textobject.textLine('ML-Numeric UF acceptance limit: <= 1.00')
                        else:
                            textobject.setFillColor('red')
                            textobject.textLine(
                                'ML-Numeric status: ' +
                                numeric_valid.get('valid label', 'invalid/NaN')
                            )
                        textobject.setFillColor('black')
                    else:
                        textobject.textLine('ML-CL is deactivated. Use ML-Numeric or SemiAnalytical.')

                    textobject.setFillColor('black')
                    textobject.setFillColor('red') if result_state['colors'][line]['fatigue'] == 'red' \
                        else textobject.setFillColor('black')
                    if result_state['fatigue'][line]['damage'] is not None:
                        textobject.textLine('Fatigue (plate/stiffeners) utilization: '+
                                            str(round(result_state['fatigue'][line]['damage'],2))+ ' * DFF('+
                                            str(result_state['fatigue'][line]['dff']) + ') = ' +
                                            str(round(result_state['fatigue'][line]['damage']*
                                                      result_state['fatigue'][line]['dff'],2)) + ' (SN-curve = '+
                                            result_state['fatigue'][line]['curve']+')')

                    else:
                        textobject.textLine('No fatigue results')

                    textobject.setFillColor('black')
                    self.c.drawText(textobject)
                    vpos -= 10
                    # The next block starts below this one.
                    vpos = min(vpos, textobject.getY() + delta - 12)
                    if textobject.continued:
                        vpos = textobject.getY() + delta - 12
                else:
                    cyl_obj = line_structure.cylinder(line_bundle)
                    textobject = self._begin_text(vpos)
                    textobject.textLine('*********** ' + line + ' ***********')
                    if cyl_obj.geometry == 9:
                        textobject.textLine(
                            'Unstiffened conical shell r1/r2: ' +
                            str(round(cyl_obj.ShellObj.cone_r1 * 1000, 2)) + ' / ' +
                            str(round(cyl_obj.ShellObj.cone_r2 * 1000, 2)) +
                            ' mm , thickness: ' + str(round(cyl_obj.ShellObj.thk * 1000, 2)) + ' mm')
                        textobject.textLine(
                            'Cone length, l: ' + str(round(cyl_obj.ShellObj.cone_length * 1000, 1)) +
                            ' mm , alpha: ' + str(round(cyl_obj.ShellObj.cone_alpha, 3)) + ' deg')
                        textobject.textLine(
                            'Equivalent cylinder r/l: ' +
                            str(round(cyl_obj.ShellObj.cone_equivalent_radius() * 1000, 2)) + ' / ' +
                            str(round(cyl_obj.ShellObj.cone_equivalent_length() * 1000, 1)) + ' mm')
                    else:
                        textobject.textLine('Cylinder radius: ' + str(round(cyl_obj.ShellObj.radius*1000,2)) +
                                            ' mm , thickness: ' +str(round(cyl_obj.ShellObj.thk*1000,2)) + ' mm')
                        textobject.textLine('Longitudinal stiffener: ' + (
                            'None' if cyl_obj.LongStfObj is None else cyl_obj.LongStfObj.get_beam_string()))
                        textobject.textLine('Ring stiffener: ' + (
                            'None' if cyl_obj.RingStfObj is None else cyl_obj.RingStfObj.get_beam_string()))
                        textobject.textLine('Heavy ring girder: ' + (
                            'None' if cyl_obj.RingFrameObj is None else cyl_obj.RingFrameObj.get_beam_string()))
                        textobject.textLine(
                            'Dist. between rings/length, l: ' + str(round(cyl_obj.ShellObj.dist_between_rings, 1)))
                        textobject.textLine(
                            'Lenght of shell, L: ' + str(round(cyl_obj.ShellObj.length_of_shell, 1)) + ' '
                            +'Total cyl. lenght, Lc: ' + str(round(cyl_obj.ShellObj.tot_cyl_length, 1)))

                    results = cyl_obj.get_utilization_factors()
                    textobject.textLine('Design axial stress/force:     ' + str(cyl_obj.sasd / 1e6) + ' MPa')
                    textobject.textLine('Design bending stress/moment:  ' + str(cyl_obj.smsd / 1e6) + ' MPa')
                    textobject.textLine('Design tosional stress/moment: ' + str(cyl_obj.tTsd / 1e6) + ' MPa')
                    textobject.textLine('Design shear stress/force:     ' + str(cyl_obj.tQsd / 1e6) + ' MPa')
                    textobject.textLine('Design lateral pressure        ' + str(cyl_obj.psd / 1e6) + ' MPa' )
                    textobject.textLine('Additional hoop stress         ' + str(cyl_obj.shsd / 1e6) + ' MPa')
                    vpos -= 40
                    for key, value in results.items():
                        if key in ['Weight', 'Need to check column buckling', 'Unstiffened conical shell detailed']:
                            continue
                        if isinstance(value, dict):
                            continue
                        if key not in ['Stiffener check', 'Stiffener check detailed']:
                            text_key = key
                            if key == 'Column stability check':
                                need_column_check = results.get('Need to check column buckling', value)
                                if need_column_check == False or value is None:
                                    continue
                                uf_text = 'N/A' if value is None else 'OK' if value else 'Not ok'
                            else:
                                uf_text = 'N/A' if value is None else str(round(value, 2))
                            if value is None:
                                uf_col = 'grey'
                            else:
                                uf_col = 'red' if any([value > 1, value == False]) else 'green'
                            textobject.setFillColor(uf_col)
                            textobject.textLine(text_key + ' : UF = ' + uf_text)
                            textobject.setFillColor('black')
                        elif key == 'Stiffener check':
                            if value is not None:
                                textobject.textLine('Stiffener requirement checks:')
                                stf_type_all = ''
                                for stf_type, chk_bool in value.items():
                                    chk_text = 'OK' if chk_bool == True else 'Not OK' if chk_bool == False else 'N/A'
                                    stf_type_all += stf_type + ' : ' + chk_text + '     '
                                textobject.textLine(stf_type_all)
                        vpos -= 10

                    self.c.drawText(textobject)
                    vpos += 10
                    if textobject.continued:
                        vpos = textobject.getY() + delta - 12
            else:
                textobject = self._begin_text(vpos)
                textobject.textLine('*********** '+line+' ***********')
                textobject.textLine('(no structural properties defined)')
                self.c.drawText(textobject)
            if vpos <= 290:
                self.c.showPage()
                vpos = 950

    # ----------------------------------------------------------------------
        self.c.showPage()
        self.draw_lines(draw_type='section')
        self.c.showPage()
        self.draw_lines(draw_type='plate')
        self.c.showPage()
        self.draw_lines(draw_type='pressure')
        self.c.showPage()
        self.draw_lines(draw_type='utilization')
        self.c.showPage()
        self.draw_lines(draw_type='sigma x')
        self.c.showPage()
        self.draw_lines(draw_type='sigma y1')
        self.c.showPage()
        self.draw_lines(draw_type='sigma y2')
        self.c.showPage()
        self.draw_lines(draw_type='tau xy')
        self.c.showPage()
        self.draw_lines(draw_type='structure type')
        self.c.showPage()

        idx, new = 0, False
        for load_name in self.data.loads.keys():
            self.draw_lines(draw_type=None, load_idx_name = [idx % 3, load_name])
            if idx % 3 == 2:
                self.c.showPage()
            idx += 1


    def draw_lines(self, draw_type = 'UF', load_idx_name = None):
        '''
        Draw the defined lines.
        :return:
        '''

        points = self.data.points
        lines = self.data.lines
        if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
            colors = self.data.result_state['colors']
        elif self.data.buckling_method == 'SemiAnalytical S3/U3':
            colors = self.data.result_state.get('SemiAnalytical colors', {})
        elif self.data.buckling_method == 'ML-Numeric (PULS based)':
            colors = self.data.result_state.get('ML buckling numeric colors', {})
        else:
            colors = self.data.result_state['ML buckling colors']

        highest_y = max([coord[1] for coord in points.values()])
        highest_x = max([coord[0] for coord in points.values()])

        if any([highest_x == 0, highest_y == 0]):
            scale = 10
        elif load_idx_name is not None:
            scale = 5
        else:
            scale = min(500/highest_y, 500/highest_x, 10)
        if draw_type == 'UF':
            origo = (50,350)
        elif load_idx_name is not None:
            origo = (50, 600 - 200*load_idx_name[0])
        else:
            origo = (50, 450)
        self.c.setLineWidth(2)
        self.c.setStrokeColor('red')
        idx, drawed_data = 0, list()
        all_line_data = self.data.result_state
        for line, pt in lines.items():
            if line not in list(self.data.line_bundles.keys()):
                continue
            line_bundle = self.data.line_bundles[line]
            line_plate = line_structure.plate(line_bundle)
            line_stiffener = line_structure.stiffener(line_bundle)
            if draw_type == 'UF':
                if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
                    try:
                        self.c.setStrokeColor('red' if 'red' in colors[line].values() else 'green')
                    except KeyError:
                        self.c.setStrokeColor('black')
                else:

                    method = line_plate.get_puls_method()
                    method = 'ultimate' if str(method).lower() in ['2', 'ultimate'] else 'buckling'
                    low = self.data.buckling_method == 'SemiAnalytical S3/U3' and \
                        all_line_data.get('SemiAnalytical', {}).get(line, {}).get('low confidence')
                    try:
                        self.c.setStrokeColor(solver_feedback.shown_color(colors[line][method], low))
                    except KeyError:
                        self.c.setStrokeColor('black')

            elif draw_type == 'section' and line_stiffener is not None:
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['section'])
                if line_stiffener.get_beam_string() not in drawed_data:
                    textobject = self.c.beginText()
                    if 400 - 20 * idx > 20:
                        textobject.setTextOrigin(50, 400 - 20 * idx)
                    else:
                        textobject.setTextOrigin(300, 400 - 20 * idx)
                    textobject.setFillColor(all_line_data['color code']['lines'][line]['section'])
                    textobject.setFont("Helvetica-Oblique", 10)
                    textobject.textLine(line_stiffener.get_beam_string())
                    self.c.drawText(textobject)
                    drawed_data.append(line_stiffener.get_beam_string())
                    idx += 1
            elif draw_type == 'plate':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['plate'])
            elif draw_type == 'pressure':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['pressure color'])
            elif draw_type == 'utilization':
                if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
                    self.c.setStrokeColor(all_line_data['color code']['lines'][line]['rp uf color'])
                elif self.data.buckling_method == 'SemiAnalytical S3/U3':
                    puls_method = line_plate.get_puls_method()
                    puls_method = 'ultimate' if str(puls_method).lower() in ['2', 'ultimate'] else 'buckling'
                    self.c.setStrokeColor(solver_feedback.shown_color(
                        all_line_data.get('SemiAnalytical colors', {}).get(line, {}).get(puls_method, 'black'),
                        all_line_data.get('SemiAnalytical', {}).get(line, {}).get('low confidence')))
                elif self.data.buckling_method == 'ML-Numeric (PULS based)':
                    puls_method = line_plate.get_puls_method()
                    puls_method = 'ultimate' if str(puls_method).lower() in ['2', 'ultimate'] else 'buckling'
                    self.c.setStrokeColor(
                        all_line_data.get('ML buckling numeric colors', {}).get(line, {}).get(puls_method, 'black')
                    )
                else:
                    puls_method = line_plate.get_puls_method()
                    puls_method = 'ultimate' if str(puls_method).lower() in ['2', 'ultimate'] else 'buckling'
                    self.c.setStrokeColor(matplotlib_colors.rgb2hex(all_line_data['ML buckling colors'][line][puls_method]))

            elif draw_type == 'sigma x':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['sigma x'])
            elif draw_type == 'sigma y1':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['sigma y1'])
            elif draw_type == 'sigma y2':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['sigma y2'])
            elif draw_type == 'tau xy':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['tau xy'])
            elif draw_type == 'structure type':
                self.c.setStrokeColor(all_line_data['color code']['lines'][line]['structure type'])
            elif load_idx_name is not None:
                points = self.data.points
                highest_y = max([coord[1] for coord in points.values()])
                highest_x = max([coord[0] for coord in points.values()])

                if any([highest_x == 0, highest_y == 0]):
                    scale = 10
                else:
                    scale = min(180 / highest_y, 300 / highest_x, 10)
                if line in self.data.loads[load_idx_name[1]][1]:
                    self.c.setStrokeColor('orange')
                else:
                    self.c.setStrokeColor('black')

            x1, y1 = points['point'+str(pt[0])][0] * scale + origo[0], \
                     points['point'+str(pt[0])][1] * scale + origo[1]
            x2, y2 = points['point'+str(pt[1])][0] * scale + origo[0], \
                     points['point'+str(pt[1])][1] * scale + origo[1]
            self.c.line(x1,y1,x2,y2)
            if load_idx_name is None:
                textobject = self.c.beginText()
                textobject.setTextOrigin(x1+(x2-x1)*0.5-5, y1 + (y2-y1)*0.5+2 )
                textobject.setFont("Helvetica-Oblique", 9)
                textobject.textLine(str(hlp.get_num(line)))
                self.c.drawText(textobject)

        if draw_type == 'UF':
            pass
        elif draw_type == 'section':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Model beam section properties')
            self.c.drawText(textobject)
        elif draw_type == 'plate':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50, 800)
            textobject.setFillColor('black')
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.textLine('Model plate thicknesses')
            self.c.drawText(textobject)
            all_thicknesses = self.data.result_state['color code']['all thicknesses']
            for idx, thk in enumerate(all_thicknesses):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(all_thicknesses.index(thk)/
                                                                                len(all_thicknesses))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(thk*1000) + ' mm')
                self.c.drawText(textobject)
        elif draw_type == 'pressure':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50, 800)
            textobject.setFillColor('black')
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.textLine('Highest pressures for lines in model')
            self.c.drawText(textobject)
            idx = 0

            pressure_map = self.data.result_state['color code']['pressure map']
            for press in pressure_map:
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(list(pressure_map).index(press)/
                                                                                len(list(pressure_map)))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(press))
                self.c.drawText(textobject)
                drawed_data.append(press)
                idx += 1
        elif draw_type == 'utilization':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50, 800)
            textobject.setFillColor('black')
            textobject.setFont("Helvetica-Oblique", 12)
            if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
                this_text = 'DNV-RP-C201 Buckling Strength of Plated Structures'
            elif self.data.buckling_method == 'SemiAnalytical S3/U3':
                this_text = 'SemiAnalytical S3/U3 utilization factors'
            elif self.data.buckling_method == 'ML-Numeric (PULS based)':
                this_text = 'ML-Numeric utilization factors'
            else:
                this_text = 'ML-CL is deactivated. Use ML-Numeric or SemiAnalytical.'

            textobject.textLine(this_text)
            self.c.drawText(textobject)

            if self.data.buckling_method == 'DNV-RP-C201 - prescriptive':
                all_utils = all_line_data['color code']['utilization map']
            elif self.data.buckling_method == 'SemiAnalytical S3/U3':
                all_utils = all_line_data['color code']['utilization map']
            elif self.data.buckling_method == 'ML-Numeric (PULS based)':
                all_utils = all_line_data['color code']['utilization map']
            else:
                all_utils = list()

            for idx, uf in enumerate(all_utils):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)
                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(uf)))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str('UF = ' +str(round(uf,1))))
                self.c.drawText(textobject)
        elif draw_type == 'structure type':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Structure types')
            self.c.drawText(textobject)
            for idx, value in enumerate(list(all_line_data['color code']['structure types map'])):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(
                    list(all_line_data['color code']['structure types map']).index(value)/
                    len(list(all_line_data['color code']['structure types map'])))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(value))
                self.c.drawText(textobject)
                drawed_data.append(value)
        elif draw_type == 'sigma x':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Global stresses - sigma x')
            self.c.drawText(textobject)
            for idx, value in enumerate(list(all_line_data['color code']['sigma x map'])):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(
                    list(all_line_data['color code']['sigma x map']).index(value)/
                    len(list(all_line_data['color code']['sigma x map'])))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(value))
                self.c.drawText(textobject)
                drawed_data.append(value)
        elif draw_type == 'sigma y1':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Global stresses - sigma y1')
            self.c.drawText(textobject)
            for idx, value in enumerate(list(all_line_data['color code']['sigma y1 map'])):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(
                    list(all_line_data['color code']['sigma y1 map']).index(value)/
                    len(list(all_line_data['color code']['sigma y1 map'])))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(value))
                self.c.drawText(textobject)
                drawed_data.append(value)
        elif draw_type == 'sigma y2':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Global stresses - sigma y2')
            self.c.drawText(textobject)
            for idx, value in enumerate(list(all_line_data['color code']['sigma y2 map'])):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(
                    list(all_line_data['color code']['sigma y2 map']).index(value)/
                    len(list(all_line_data['color code']['sigma y2 map'])))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(value))
                self.c.drawText(textobject)
                drawed_data.append(value)
        elif draw_type == 'tau xy':
            textobject = self.c.beginText()
            textobject.setTextOrigin(50,800)
            textobject.setFont("Helvetica-Oblique", 15)
            textobject.setFillColor('black')
            textobject.textLine('Global stresses - tau xy')
            self.c.drawText(textobject)
            for idx, value in enumerate(list(all_line_data['color code']['tau xy map'])):
                textobject = self.c.beginText()
                if 400 - 20 * idx > 20:
                    textobject.setTextOrigin(50, 400 - 20 * idx)
                else:
                    textobject.setTextOrigin(300, 400 - 20 * idx)

                textobject.setFillColor(matplotlib.colors.rgb2hex(cmap_sections(
                    list(all_line_data['color code']['tau xy map']).index(value)/
                    len(list(all_line_data['color code']['tau xy map'])))))
                textobject.setFont("Helvetica-Oblique", 10)
                textobject.textLine(str(value))
                self.c.drawText(textobject)
                drawed_data.append(value)
        elif load_idx_name is not None:
            for lidx, loadtext in enumerate(reversed(self.data.loads[load_idx_name[1]][0].get_report_string())):
                textobject = self.c.beginText()
                textobject.setTextOrigin(370 , origo[1]+50+ 11*lidx)
                textobject.setFont("Helvetica-Oblique", 11)
                textobject.setFillColor('black')
                textobject.textLine(loadtext)
                self.c.drawText(textobject)

    def coord(self, x, y, unit=1):
        """
        # http://stackoverflow.com/questions/4726011/wrap-text-in-a-table-reportlab
        Helper class to help position flowables in Canvas objects
        """
        x, y = x * unit, self.height - y * unit
        return x, y

        # ----------------------------------------------------------------------

    def createParagraph(self, ptext, x, y, style=None):
        """"""
        if not style:
            style = self.styles["Normal"]
        p = Paragraph(ptext, style=style)
        p.wrapOn(self.c, self.width, self.height)
        p.drawOn(self.c, *self.coord(x, y, mm))

    # ----------------------------------------------------------------------
    def savePDF(self):
        """"""
        self.c.save()

    # ----------------------------------------------------------------------

    def createTable(self):
        '''
        Create a table of results for all lines.
        '''

        table_all = []
        result_state = self.data.result_state

        cylinders = False
        flat_plates = False
        idx = -1

        for line in sorted(self.data.lines.keys()):
            if line not in self.data.line_bundles:
                continue

            idx += 1
            line_bundle = self.data.line_bundles[line]

            if not line_structure.has_cylinder(line_bundle) and cylinders is False:
                flat_plates = True

                if len(table_all) == 0:
                    headers = [
                        'Line', 'pl thk', 's', 'web h', 'web thk', 'fl. w', 'fl. thk',
                        'sig x1', 'sig x2', 'sig y1', 'sig y2', 'tau xy',
                        'max press.', 'sec. mod', 'min sec.', 'min plt',
                        'shr area', 'min shr A', 'fat uf', 'buc uf'
                    ]
                    table_all.append(headers)

                struc_obj = line_structure.structure(line_bundle)
                pressure = round(self.data.highest_pressures[line]['normal'] / 1000, 0)

                try:
                    buckling_uf = str(round(highest_buckling_utilization(result_state['buckling'][line]), 2))
                except (TypeError, KeyError, ValueError):
                    buckling_uf = None

                if result_state['fatigue'][line]['damage'] is not None:
                    fat_uf = round(result_state['fatigue'][line]['damage'], 3)
                else:
                    fat_uf = result_state['fatigue'][line]['damage']

                data = [
                    line,
                    str(struc_obj.Plate.get_pl_thk() * 1000),
                    str(struc_obj.Plate.get_s() * 1000),
                    str('' if struc_obj.Stiffener is None else struc_obj.Stiffener.get_web_h() * 1000),
                    str('' if struc_obj.Stiffener is None else struc_obj.Stiffener.get_web_thk() * 1000),
                    str('' if struc_obj.Stiffener is None else struc_obj.Stiffener.get_fl_w() * 1000),
                    str('' if struc_obj.Stiffener is None else struc_obj.Stiffener.get_fl_thk() * 1000),
                    str(round(struc_obj.Plate.sigma_x1, 0)),
                    str(round(struc_obj.Plate.sigma_x2, 0)),
                    str(round(struc_obj.Plate.sigma_y1, 0)),
                    str(round(struc_obj.Plate.sigma_y2, 0)),
                    str(round(struc_obj.Plate.tau_xy, 0)),
                    str(round(pressure, 2) * 1000),
                    str(int(min(result_state['section_modulus'][line]['sec_mod']) * 1000 ** 3)),
                    str(int(result_state['section_modulus'][line]['min_sec_mod'] * 1000 ** 3)),
                    str(round(result_state['thickness'][line]['min_thk'], 2)),
                    str(int(result_state['shear_area'][line]['shear_area'] * 1000 ** 2)),
                    str(int(result_state['shear_area'][line]['min_shear_area'] * 1000 ** 2)),
                    fat_uf,
                    buckling_uf
                ]

                table_all.append(data)

            elif not flat_plates:
                cylinders = True

                if len(table_all) == 0:
                    headers = [
                        'Line', 'Radius', 'Thickness', 'Span', 'Tot. length',
                        'Axial stress', 'Bend stress', 'Tors. stress', 'Shear stress',
                        'Lat. press.', 'Hoop stress',
                        'UF shell', 'UF long. stf.', 'UF ring. stf.', 'UF girder'
                    ]
                    table_all.append(headers)

                cyl_obj = line_structure.cylinder(line_bundle)

                if cyl_obj.geometry == 9:
                    radius = 'r1/r2 ' + str(round(cyl_obj.ShellObj.cone_r1 * 1000, 2)) + '/' + \
                             str(round(cyl_obj.ShellObj.cone_r2 * 1000, 2))
                    span = round(cyl_obj.ShellObj.cone_length, 1)
                    tot_length = round(cyl_obj.ShellObj.cone_equivalent_length(), 1)
                else:
                    radius = round(cyl_obj.ShellObj.radius * 1000, 2)
                    span = round(cyl_obj.ShellObj.dist_between_rings, 1)
                    tot_length = round(cyl_obj.ShellObj.length_of_shell, 1)
                thickness = round(cyl_obj.ShellObj.thk * 1000, 2)

                sigma_axial = cyl_obj.sasd / 1e6
                sigma_bend = cyl_obj.smsd / 1e6
                sigma_tors = cyl_obj.tTsd / 1e6
                tau_xy = cyl_obj.tQsd / 1e6
                lat_press = cyl_obj.psd / 1e6
                sigma_hoop = cyl_obj.shsd / 1e6

                results = cyl_obj.get_utilization_factors()

                shell_uf = results['Unstiffened conical shell'] if cyl_obj.geometry == 9 else results['Unstiffened shell']
                data = [
                    line,
                    radius,
                    thickness,
                    span,
                    tot_length,
                    sigma_axial,
                    sigma_bend,
                    sigma_tors,
                    tau_xy,
                    lat_press,
                    sigma_hoop,
                    round(0 if shell_uf is None else shell_uf, 2),
                    round(0 if results['Longitudinal stiffened shell'] is None else results[
                        'Longitudinal stiffened shell'], 2),
                    round(0 if results['Ring stiffened shell'] is None else results['Ring stiffened shell'], 2),
                    round(0 if results['Heavy ring frame'] is None else results['Heavy ring frame'], 2),
                ]

                table_all.append([str(data_item) for data_item in data])

        if not table_all:
            table_all = [['No reportable structural results found']]

        if cylinders:
            t = Table(table_all, colWidths=[0.7 * inch])
        else:
            t = Table(table_all, colWidths=[0.55 * inch])

        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.5, colors.gray),
            ('BACKGROUND', (0, 0), (-1, -1), colors.lightblue),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('FONTSIZE', (0, 4), (-1, 4), 8),
            ('TEXTFONT', (0, 1), (-1, 1), 'Times-Bold'),
            ('TEXTFONT', (0, 4), (-1, 4), 'Times-Bold'),
        ]))

        faulty = [line for line, _, _ in cone_unit_fault.faulty_in_lines(self.data.line_bundles)] \
            if cylinders else []
        return [t] + [Paragraph(line + ': ' + cone_unit_fault.NOTE, getSampleStyleSheet()['Normal'])
                      for line in faulty]


if __name__ == '__main__':
    import multiprocessing, ctypes, tkinter
    import main_application as app
    multiprocessing.freeze_support()
    errorCode = ctypes.windll.shcore.SetProcessDpiAwareness(2)
    root = tkinter.Tk()
    my_app = app.Application(root)
    ship_example = r'C:\Github\ANYstructure\ship_section_example.txt'
    my_app.openfile(ship_example)
    #
    my_app.table_generate()
    #my_app.report_generate(autosave=True)
    # doc = LetterMaker("example.pdf", "The MVP", 10, to_report_gen)
    # doc.createDocument()
    # doc.savePDF()

