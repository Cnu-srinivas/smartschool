<?php

defined('BASEPATH') or exit('No direct script access allowed');

class StudentModule_lib
{

    private $allModules = array();
    protected $modules;
    public $perm_category;

    public function __construct()
    {
        $this->CI      = &get_instance();
        $this->modules = array();
        self::loadModule(); //Initiate the userroles
        $this->CI->load->library('session');
    }

    public function loadModule()
    {
        if ($this->CI->session->has_userdata('student')) {
            $this->student = $this->CI->session->userdata('student');

            $this->allModules = $this->CI->Module_model->get_userpermission($this->student['role']);
            $role_name        = $this->student['role'];
            if (!empty($this->allModules)) {
                foreach ($this->allModules as $mod_key => $mod_value) {

                    if (array_key_exists($role_name, (array)$mod_value)) {

                        if ($mod_value->{$role_name} == 1) {
                            $this->modules[$mod_value->short_code] = true;
                        } else {
                            $this->modules[$mod_value->short_code] = false;
                        }

                    }else{
                         $this->modules[$mod_value->short_code] = false;
                    }
                }
            }
        }
    }

    public function hasActive($module = null)
    {

        if (isset($this->modules[$module]) && $this->modules[$module]) {
            return true;
        }

        return false;
    }

    /**
     * Server-side enforcement of the student/parent panel module switches
     * (permission_student) and, optionally, of the system module (permission_group).
     * Call from portal controllers; denies access when the module is disabled
     * for the logged-in role.
     */
    public function requireActive($module, $system_module = null)
    {
        $allowed = $this->hasActive($module);
        if ($allowed && $system_module !== null) {
            $this->CI->load->library('module_lib');
            $allowed = $this->CI->module_lib->hasModule($system_module) && $this->CI->module_lib->hasActive($system_module);
        }
        if (!$allowed) {
            $this->deny();
        }
        return true;
    }

    /**
     * Stops the request: 403 for AJAX calls, otherwise the portal "unauthorized" page.
     */
    public function deny()
    {
        if ($this->CI->input->is_ajax_request()) {
            $this->CI->output->set_status_header(403);
            header('Content-Type: application/json');
            echo json_encode(array('status' => 0, 'error' => '', 'message' => 'Access denied'));
            exit;
        }
        redirect('user/user/unauthorized');
    }

}
