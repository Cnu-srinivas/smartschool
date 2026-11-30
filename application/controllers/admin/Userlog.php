<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class Userlog extends Admin_Controller
{

    public function __construct()
    {
        parent::__construct();
    }

    public function index()
    {
        if (!$this->rbac->hasPrivilege('user_log', 'can_view')) {
            access_denied();
        }
        $this->session->set_userdata('top_menu', 'Reports');
        $this->session->set_userdata('sub_menu', 'Reports/userlog');
        $userlogList                = $this->userlog_model->get();
        $data['userlogList']        = $userlogList;
        $data['userlogStaffList']   = $this->userlog_model->getByRoleStaff();
        $data['userlogStudentList'] = $this->userlog_model->getByRole('student');
        $data['userlogParentList']  = $this->userlog_model->getByRole('parent');
        $this->load->view('layout/header', $data);
        $this->load->view('admin/userlog/userlogList', $data);
        $this->load->view('layout/footer', $data);
    }

    public function getDatatable()
    {
        if (!$this->rbac->hasPrivilege('user_log', 'can_view')) {
            access_denied();
        }
        $userlog = $this->userlog_model->getAllRecord();
        $userlog = json_decode($userlog);
        $dt_data = array();
        if (!empty($userlog->data)) {
             
            foreach ($userlog->data as $key => $value) {

                $row   = array();
                $row[] = $value->user;
                $row[] = ucfirst($value->role);
                $row[] = ($value->class_name != "") ? $value->class_name . "(" . $value->section_name . ")" : "";
                $row[] = $value->ipaddress;
                $row[] = $this->customlib->dateyyyymmddToDateTimeformat($value->login_datetime);
                $row[] = $value->user_agent;

                $dt_data[] = $row;
            }
        }

        $json_data = array(
            "draw"            => intval($userlog->draw),
            "recordsTotal"    => intval($userlog->recordsTotal),
            "recordsFiltered" => intval($userlog->recordsFiltered),
            "data"            => $dt_data,
        );

        echo json_encode($json_data);
    }

    public function getStudentDatatable()
    {
        if (!$this->rbac->hasPrivilege('user_log', 'can_view')) {
            access_denied();
        }
        $userlog = $this->userlog_model->getAllRecordByRole('student');
        $userlog = json_decode($userlog);

        $dt_data = array();
        if (!empty($userlog->data)) {
            foreach ($userlog->data as $key => $value) {

                $row   = array();
                $row[] = $value->user;
                $row[] = ucfirst($value->role);
                $row[] = ($value->class_name != "") ? $value->class_name . "(" . $value->section_name . ")" : "";
                $row[] = $value->ipaddress;
                $row[] = $this->customlib->dateyyyymmddToDateTimeformat($value->login_datetime);
                $row[] = $value->user_agent;

                $dt_data[] = $row;
            }
        }

        $json_data = array(
            "draw"            => intval($userlog->draw),
            "recordsTotal"    => intval($userlog->recordsTotal),
            "recordsFiltered" => intval($userlog->recordsFiltered),
            "data"            => $dt_data,
        );
        echo json_encode($json_data);
    }

    public function getParentDatatable()
    {
        if (!$this->rbac->hasPrivilege('user_log', 'can_view')) {
            access_denied();
        }
        $userlog = $this->userlog_model->getAllRecordByRole('parent');
        $userlog = json_decode($userlog);

        $dt_data = array();
        if (!empty($userlog->data)) {
            foreach ($userlog->data as $key => $value) {

                $row   = array();
                $row[] = $value->user;
                $row[] = ucfirst($value->role);
                $row[] = $value->ipaddress;
                $row[] = $this->customlib->dateyyyymmddToDateTimeformat($value->login_datetime);
                $row[] = $value->user_agent;

                $dt_data[] = $row;
            }
        }

        $json_data = array(
            "draw"            => intval($userlog->draw),
            "recordsTotal"    => intval($userlog->recordsTotal),
            "recordsFiltered" => intval($userlog->recordsFiltered),
            "data"            => $dt_data,
        );
        echo json_encode($json_data);
    }

    public function getStaffDatatable()
    {
        if (!$this->rbac->hasPrivilege('user_log', 'can_view')) {
            access_denied();
        }
        $userlog = $this->userlog_model->getAllRecordByStaff();
        $userlog = json_decode($userlog);

        $dt_data = array();
        if (!empty($userlog->data)) {
            foreach ($userlog->data as $key => $value) {

                $row   = array();
                $row[] = $value->user;
                $row[] = ucfirst($value->role);
                $row[] = $value->ipaddress;
                $row[] = $this->customlib->dateyyyymmddToDateTimeformat($value->login_datetime);
                $row[] = $value->user_agent;

                $dt_data[] = $row;
            }
        }

        $json_data = array(
            "draw"            => intval($userlog->draw),
            "recordsTotal"    => intval($userlog->recordsTotal),
            "recordsFiltered" => intval($userlog->recordsFiltered),
            "data"            => $dt_data,
        );
        echo json_encode($json_data);
    }

    public function delete()
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }
        if ($this->input->server('REQUEST_METHOD') != 'POST') {
            show_error('Method Not Allowed', 405);
        }
        $this->userlog_model->userlog_delete();
        $array = array('status' => 'success', 'error' => '', 'message' => $this->lang->line('delete_message'));
        echo json_encode($array);
    }

}
