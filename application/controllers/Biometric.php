<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class Biometric extends MY_Controller
{

    public function __construct()
    {
        parent::__construct();

        $this->load->helper('json_output');
        $this->load->library('mailsmsconf');
        $this->load->model(['setting_model', 'student_model', 'stuattendence_model', 'studentAttendaceSetting_model', 'staffAttendaceSetting_model']);
    }

    public function index()
    {
        $method = $this->input->server('REQUEST_METHOD');
        if ($method != 'POST') {
            json_output(400, array('status' => 400, 'message' => 'Bad request.'));
        } else {

            $attendence_param = file_get_contents('php://input');
            $params           = json_decode(file_get_contents('php://input'), true);
            $settings         = $this->setting_model->getSchoolDetail();

            if (!$settings->biometric) {
                json_output(403, array('status' => 403, 'message' => 'Biometric attendance is disabled.'));
                return;
            }

            if (empty($params) || !is_array($params)) {
                json_output(400, array('status' => 400, 'message' => 'No Parameter Found'));
                return;
            }

            $serial_number = isset($params['serial_number']) ? trim((string) $params['serial_number']) : '';
            $user_id       = isset($params['user_id']) ? trim((string) $params['user_id']) : '';
            $punch_time    = isset($params['t']) ? trim((string) $params['t']) : '';

            if ($serial_number === '' || $user_id === '' || $punch_time === '' || strtotime($punch_time) === false) {
                json_output(400, array('status' => 400, 'message' => 'Invalid parameters.'));
                return;
            }

            // Strict comparison against the configured device list (no type juggling, no empty entries).
            $total_devices = array_filter(array_map('trim', explode(",", (string) $settings->biometric_device)), 'strlen');
            $device_found  = false;
            foreach ($total_devices as $device) {
                if (hash_equals((string) $device, $serial_number)) {
                    $device_found = true;
                    break;
                }
            }

            if (!$device_found) {
                json_output(403, array('status' => 403, 'message' => 'Unknown device.'));
                return;
            }

            $record_data = $this->student_model->biometric_attendance($user_id);

            if (!$record_data) {
                json_output(404, array('status' => 404, 'message' => 'User not found.'));
                return;
            }

            $insert_result = null;
            if ($record_data->table_type == "staff") {
                $insert_record = array(
                    'date'                     => date('Y-m-d', strtotime($punch_time)),
                    'staff_id'                 => $record_data->id,
                    'staff_attendance_type_id' => '',
                    'biometric_attendence'     => 1,
                    'remark'                   => '',
                    'created_at'               => $punch_time,
                    'biometric_device_data'    => $attendence_param,
                );
                $insert_result = $this->staffattendancemodel->onlineattendence($insert_record);
            } elseif ($record_data->table_type == "student") {
                // For the student half of the UNION lookup, "id" holds student_session.id.
                // The lookup does not return class_section_id, so resolve it from the enrolment row.
                $class_section = $this->db->select('class_sections.id')
                    ->from('student_session')
                    ->join('class_sections', 'class_sections.class_id = student_session.class_id and class_sections.section_id = student_session.section_id')
                    ->where('student_session.id', $record_data->id)
                    ->get()
                    ->row();

                if (!$class_section) {
                    json_output(200, array('status' => 200, 'message' => 'Attendance setting not configured, or contact to admin'));
                    return;
                }

                $insert_record = array(
                    'date'                  => date('Y-m-d', strtotime($punch_time)),
                    'student_session_id'    => $record_data->id,
                    'attendence_type_id'    => '',
                    'biometric_attendence'  => 1,
                    'remark'                => '',
                    'created_at'            => $punch_time,
                    'biometric_device_data' => $attendence_param,
                );
                $insert_result = $this->stuattendence_model->onlineattendence($insert_record, $class_section->id);
            }

            if ($insert_result === 1 || $insert_result === true) {
                json_output(200, array('status' => 200, 'message' => 'Attendance submitted'));
            } elseif ($insert_result === 2) {
                json_output(200, array('status' => 200, 'message' => 'Attendance setting not configured, or contact to admin'));
            } else {
                json_output(200, array('status' => 200, 'message' => 'Attendance already submitted'));
            }
        }
    }
}
