<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class Syllabus extends Student_Controller
{

    public function __construct()
    {
        parent::__construct();
        $this->load->library('media_storage');
        $this->sch_setting_detail = $this->setting_model->getSetting();
        $this->start_weekday      = strtolower($this->sch_setting_detail->start_week);
        // "Syllabus Status" page has its own panel switch; the rest is the lesson plan
        if ($this->router->fetch_method() == 'status') {
            $this->studentmodule_lib->requireActive('syllabus_status');
        } else {
            $this->studentmodule_lib->requireActive('lesson_plan', 'lesson_plan');
        }
    }

    /**
     * True when the lesson-plan entry (subject_syllabus) belongs to the current class/section.
     */
    private function is_class_syllabus($subject_syllabus_id)
    {
        if (empty($subject_syllabus_id) || !is_numeric($subject_syllabus_id)) {
            return false;
        }
        $current = $this->customlib->getStudentCurrentClsSection();
        return $this->db->from('subject_syllabus')
            ->join('topic', 'topic.id = subject_syllabus.topic_id')
            ->join('lesson', 'lesson.id = topic.lesson_id')
            ->join('subject_group_class_sections', 'subject_group_class_sections.id = lesson.subject_group_class_sections_id')
            ->join('class_sections', 'class_sections.id = subject_group_class_sections.class_section_id')
            ->where('subject_syllabus.id', (int) $subject_syllabus_id)
            ->where('class_sections.class_id', (int) $current->class_id)
            ->where('class_sections.section_id', (int) $current->section_id)
            ->count_all_results() > 0;
    }

    public function index()
    {
        $this->session->set_userdata('top_menu', 'syllabus');
        $monday                  = strtotime("last " . $this->start_weekday);
        $monday                  = date('w', $monday) == date('w') ? $monday + 7 * 86400 : $monday;
        $sunday                  = strtotime(date("Y-m-d", $monday) . " +6 days");
        $this_week_start         = date("Y-m-d", $monday);
        $this_week_end           = date("Y-m-d", $sunday);
        $data['this_week_start'] = date($this->customlib->getSchoolDateFormat(), $this->customlib->dateyyyymmddTodateformat($this_week_start));
        $data['this_week_end']   = date($this->customlib->getSchoolDateFormat(), $this->customlib->dateyyyymmddTodateformat($this_week_end));
        $this->load->view('layout/student/header', $data);
        $this->load->view('user/syllabus/syllabus', $data);
        $this->load->view('layout/student/footer', $data);
    }

    public function get_weekdates()
    {
        $this->session->set_userdata('top_menu', 'Time_table');
        $this_week_start         = $this->customlib->dateFormatToYYYYMMDD($_POST['date']);
        $prev_week_start         = date("Y-m-d", strtotime('last ' . $this->start_weekday, strtotime($this_week_start)));
        $next_week_start         = date("Y-m-d", strtotime('next ' . $this->start_weekday, strtotime($this_week_start)));
        $this_week_end           = date("Y-m-d", strtotime($this_week_start . " +6 day"));
        $data['this_week_start'] = $this->customlib->dateformat($this_week_start);
        $data['this_week_end']   = $this->customlib->dateformat($this_week_end);
        $data['prev_week_start'] = $this->customlib->dateformat($prev_week_start);
        $data['next_week_start'] = $this->customlib->dateformat($next_week_start);
        $student_current_class   = $this->customlib->getStudentCurrentClsSection();
        $student_id              = $this->customlib->getStudentSessionUserID();
        $student                 = $this->student_model->get($student_id);
        $days                    = $this->customlib->getDaysname();
        $days_record             = array();
        $student_data            = $this->syllabus_model->get_studentsyllabus($student_current_class);
        $data['student_data']    = $student_data;
        foreach ($days as $day_key => $day_value) {
            $days_record[$day_key] = $day_value;
        }
        $data['timetable'] = $days_record;
        $this->load->view('user/syllabus/_get_weekdates', $data);
    }

    public function get_subject_syllabus()
    {
        $data['subject_syllabus_id'] = $this->input->post('subject_syllabus_id');
        if (!$this->is_class_syllabus($data['subject_syllabus_id'])) {
            $this->studentmodule_lib->deny();
        }
        $data['result']              = $this->syllabus_model->get_subject_syllabus_student($data);         
        $this->load->view('user/syllabus/_get_subject_syllabus', $data);
    }

    public function check_subject_syllabus($subject_group_subject_id, $date, $time_from, $time_to, $subject_group_class_section_id)
    {
        // unused legacy helper that takes the class-section from the URL
        $this->studentmodule_lib->deny();
        $data['subject_group_subject_id']       = $subject_group_subject_id;
        $data['date']                           = $date;
        $data['time_from']                      = $time_from;
        $data['time_to']                        = $time_to;
        $data['subject_group_class_section_id'] = $subject_group_class_section_id;
        $data['result']                         = $this->syllabus_model->get_subject_syllabus_student($data);
        $this->load->view('user/syllabus/_get_subject_syllabus', $data);
    }
    
    public function download($id)
    {      
        if (!$this->is_class_syllabus($id)) {
            $this->studentmodule_lib->deny();
        }
        $result=$this->lessonplan_model->getSyllabusById($id); 
        $attachment_img_name = $this->media_storage->filedownload($result->attachment,"./uploads/syllabus_attachment/");
    }
    
    public function lacture_video_download($id)
    {      
        if (!$this->is_class_syllabus($id)) {
            $this->studentmodule_lib->deny();
        }
        $result=$this->lessonplan_model->getSyllabusById($id); 
        $attachment_img_name = $this->media_storage->filedownload($result->lacture_video,"./uploads/syllabus_attachment/lacture_video/");
    }

    public function status()
    {
        $this->session->set_userdata('top_menu', 'syllabus/status');
        $student_current_class = $this->customlib->getStudentCurrentClsSection();
        $student_id            = $this->customlib->getStudentSessionUserID();
        $student               = $this->student_model->get($student_id);
        $subjects              = $this->syllabus_model->getmysubjects($student_current_class->class_id, $student_current_class->section_id);

        foreach ($subjects as $key => $value) {
            $show_status     = 0;
            $teacher_summary = array();
            $lesson_result   = array();
            $complete        = 0;
            $incomplete      = 0;
            $array[]         = $value;
            $subject_details = $this->syllabus_model->get_subjectstatus($value->subject_group_subjects_id, $value->subject_group_class_sections_id);
            if ($subject_details[0]->total != 0) {

                $complete   = ($subject_details[0]->complete / $subject_details[0]->total) * 100;
                $incomplete = ($subject_details[0]->incomplete / $subject_details[0]->total) * 100;
                
                if ($value->code) {
                    $lebel = ' (' . $value->code . ')';
                } else {
                    $lebel = '';
                }
                
                $data['subjects_data'][$value->subject_group_subjects_id] = array(
                    'lebel'      => $value->name .' '. $lebel,
                    'complete'   => round($complete),
                    'incomplete' => round($incomplete),
                    'id'         => $value->subject_group_subjects_id . '_' . $value->code,
                    'total'      => $subject_details[0]->total,
                    'name'       => $value->name,
                    'graph_id'   => $value->subject_group_subjects_id . time(),
                );
            } else {
                if ($value->code) {
                    $lebel = ' (' . $value->code . ')';
                } else {
                    $lebel = '';
                }
                
                $data['subjects_data'][$value->subject_group_subjects_id] = array(
                    'lebel'      => $value->name .' '. $lebel,
                    'complete'   => 0,
                    'incomplete' => 0,
                    'id'         => $value->subject_group_subjects_id . '_' . $value->code,
                    'total'      => 0,
                    'name'       => $value->name,
                    'graph_id'   => $value->subject_group_subjects_id . time(),
                );
            }

            $syllabus_report = $this->syllabus_model->get_subjectsyllabussreport($value->subject_group_subjects_id, $value->subject_group_class_sections_id);
            $lesson_result   = array();
            foreach ($syllabus_report as $syllabus_reportkey => $syllabus_reportvalue) {

                $topic_data     = array();
                $topic_result   = $this->syllabus_model->get_topicbylessonid($syllabus_reportvalue['id']);
                $topic_complete = 0;
                foreach ($topic_result as $topic_resultkey => $topic_resultvalue) {
                    if ($topic_resultvalue['status'] == 1) {
                        $topic_complete++;
                    }

                    $topic_data[] = array('name' => $topic_resultvalue['name'], 'status' => $topic_resultvalue['status'], 'complete_date' => $topic_resultvalue['complete_date']);
                }
                $total_topic = count($topic_data);
                if ($total_topic > 0) {
                    $incomplete_percent = round((($total_topic - $topic_complete) / $total_topic) * 100);
                    $complete_percent   = round(($topic_complete / $total_topic) * 100);
                } else {
                    $incomplete_percent = 0;
                    $complete_percent   = 0;
                }

                $show_status     = 1;
                $lesson_result[] = array('name' => $syllabus_reportvalue['name'], 'topics' => $topic_data, 'incomplete_percent' => $incomplete_percent, 'complete_percent' => $complete_percent);
            }

            $data['subjects_data'][$value->subject_group_subjects_id]['lesson_summary'] = $lesson_result;
        }

        $data['status'] = array('1' => $this->lang->line('complete'), '0' => $this->lang->line('incomplete'));
        $this->load->view('layout/student/header', $data);
        $this->load->view('user/syllabus/status', $data);
        $this->load->view('layout/student/footer', $data);
    }

    public function addmessage()
    {
        $student_id = $this->customlib->getStudentSessionUserID();
        $this->form_validation->set_rules('message', $this->lang->line('comment'), 'trim|required|xss_clean');
        if ($this->form_validation->run() == false) {
            $msg = array(
                'message' => form_error('message'),
            );
            $array = array('status' => 'fail', 'error' => $msg, 'message' => '');
        } elseif (!$this->is_class_syllabus($this->input->post("subject_syllabus_id"))) {
            $array = array('status' => 'fail', 'error' => array('message' => $this->lang->line('something_went_wrong')), 'message' => '');
        } else {
            $data = array(
                'subject_syllabus_id' => $this->input->post("subject_syllabus_id"),
                'type'                => 'student',
                'student_id'          => $student_id,                 
                'message'             => $this->input->post("message"),
                'created_date'        => date('Y-m-d H:i:s'),
            );

            $this->syllabus_model->addmessage($data);
            $msg   = $this->lang->line('success_message');
            $array = array('status' => 'success', 'error' => '', 'message' => $msg);
        }

        echo json_encode($array);
    }

    public function getmessage()
    {
        $subject_syllabus_id      = $this->input->post("subject_syllabus_id");
        if (!$this->is_class_syllabus($subject_syllabus_id)) {
            $this->studentmodule_lib->deny();
        }
        $data['messagelist']      = $this->syllabus_model->getstudentmessage($subject_syllabus_id);
        $data['sch_setting']      = $this->sch_setting_detail;
        $data['login_student_id'] = $this->customlib->getStudentSessionUserID();
        $page                     = $this->load->view('user/syllabus/_get_message', $data, true);
        $array                    = array('status' => 'success', 'error' => '', 'page' => $page, 'message' => $this->lang->line('success_message'));
        echo json_encode($array);
    }

    public function deletemessage()
    {
        $fourm_id = $this->input->post('fourm_id');
        // only the student's own comments
        $own = $this->db->from('lesson_plan_forum')
            ->where('id', (int) $fourm_id)
            ->where('type', 'student')
            ->where('student_id', (int) $this->customlib->getStudentSessionUserID())
            ->count_all_results();
        if (!$own) {
            $this->studentmodule_lib->deny();
        }
        $this->syllabus_model->deletemessage($fourm_id);

    }

}
