<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class Roles extends Admin_Controller
{
    private $perm_category = array();

    public function __construct()
    {
        parent::__construct();
        $this->load->config('mailsms');
        $this->perm_category = $this->config->item('perm_category');
    }

    /**
     * The Super Admin role (roles.is_superadmin = 1) bypasses RBAC; its name
     * and permissions must not be changed and it must never be deleted.
     */
    private function is_superadmin_role($role_id)
    {
        $row = $this->db->select('is_superadmin')->where('id', (int) $role_id)->get('roles')->row();
        return ($row && (int) $row->is_superadmin === 1);
    }

    /**
     * Only the real Super Admin role may be called "Super Admin".
     */
    public function _valid_role_name($str)
    {
        if (strcasecmp(trim((string) $str), 'Super Admin') === 0) {
            $this->form_validation->set_message('valid_role_name', $this->lang->line('record_already_exist'));
            return false;
        }
        return true;
    }

    public function index()
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }

        $data['title'] = 'Add Role';
        $this->session->set_userdata('top_menu', 'System Settings');
        $this->session->set_userdata('sub_menu', 'admin/roles');

        $this->form_validation->set_rules(
            'name',
            $this->lang->line('name'),
            array(
                'required',
                array('check_exists', array($this->role_model, 'valid_check_exists')),
                array('valid_role_name', array($this, '_valid_role_name')),
            )
        );
        if ($this->form_validation->run() == false) {
            $listroute         = $this->role_model->get();
            $data['listroute'] = $listroute;
            $this->load->view('layout/header');
            $this->load->view('admin/roles/create', $data);
            $this->load->view('layout/footer');
        } else {
            $data = array(
                'name' => $this->input->post('name'),
            );
            $this->role_model->add($data);
            $this->session->set_flashdata('msg', '<div class="alert alert-success text-left">' . $this->lang->line('success_message') . '</div>');
            redirect('admin/roles');
        }
    }

    public function permission($id)
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }
        $data['title'] = 'Add Role';
        $data['id']    = $id;
        $role          = $this->role_model->get($id);

        $data['role']    = $role;
        $role_permission = $this->role_model->find($role['id']);

        $data['role_permission'] = $role_permission;

        if ($this->input->server('REQUEST_METHOD') == "POST") {        

            if (empty($role) || $this->is_superadmin_role($id)) {
                access_denied();
            }
            $per_cat_post = $this->input->post('per_cat');
            // always save against the role in the URL, never a posted role id
            $role_id      = $role['id'];
            if (!is_array($per_cat_post)) {
                $per_cat_post = array();
            }
            $to_be_insert = array();
            $to_be_update = array();
            $to_be_delete = array();
            foreach ($per_cat_post as $per_cat_post_key => $per_cat_post_value) {
                $insert_data = array();
                $ar          = array();
                foreach ($this->perm_category as $per_key => $per_value) {
                    $chk_val = $this->input->post($per_value . "-perm_" . $per_cat_post_value);

                    if (isset($chk_val)) {
                        $insert_data[$per_value] = 1;
                    } else {
                        $ar[$per_value] = 0;
                    }
                }

                $prev_id = $this->input->post('roles_permissions_id_' . $per_cat_post_value);
                if ($prev_id != 0) {

                    if (!empty($insert_data)) {
                        $insert_data['id'] = $prev_id;
                        $to_be_update[]    = array_merge($ar, $insert_data);
                    } else {
                        $to_be_delete[] = $prev_id;
                    }
                } elseif (!empty($insert_data)) {
                    $insert_data['role_id']     = $role_id;
                    $insert_data['perm_cat_id'] = $per_cat_post_value;
                    $to_be_insert[]             = array_merge($ar, $insert_data);
                }
            }

            $this->role_model->getInsertBatch($role_id, $to_be_insert, $to_be_update, $to_be_delete);
            redirect('admin/roles/permission/' . $id);
        }

        $this->load->view('layout/header');
        $this->load->view('admin/roles/allotmodule', $data);
        $this->load->view('layout/footer');
    }

    public function savecheck()
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }
        $this->form_validation->set_error_delimiters('<p>', '</p>');
        $this->form_validation->set_rules('action', $this->lang->line('class'), 'required|trim|xss_clean');
        $this->form_validation->set_rules('per_cat', $this->lang->line('section'), 'required|trim|xss_clean');
        $this->form_validation->set_rules('role_id', $this->lang->line('subject'), 'required|trim|xss_clean');
        $this->form_validation->set_rules('add_remove', $this->lang->line('session'), 'required|trim|xss_clean');

        if ($this->form_validation->run() == false) {
            $data = array(
                'action'   => form_error('action'),
                'per_cat' => form_error('per_cat'),
                'role_id' => form_error('role_id'),
                'add_remove' => form_error('add_remove'),
            );
            $array = array('status' => 0, 'error' => $data);
            echo json_encode($array);
        } else {

            $action   = $this->input->post('action');
            $role_id  = $this->input->post('role_id');
            $value    = $this->input->post('add_remove');
            $role_row = $this->role_model->get($role_id);
            if (!in_array($action, $this->perm_category, true) || !in_array((string) $value, array('0', '1'), true)
                || empty($role_row) || $this->is_superadmin_role($role_id)) {
                echo json_encode(array('status' => 0, 'error' => array('action' => '<p>Access denied</p>')));
                return;
            }

                $update_array=[
                    'action'=>$this->input->post('action'),
                    'perm_cat_id'=>$this->input->post('per_cat'),
                    'role_id'=>$this->input->post('role_id'),
                    'value'=>$this->input->post('add_remove')
                ];
 
            $this->role_model->updatePermission($update_array);
            $array = array('status' => 1, 'error' => '', 'message' => $this->lang->line('permission_updated_successfully'));
            echo json_encode($array);
        }
    }

    public function edit($id)
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }
        $data['title']    = 'Edit Role';
        $data['id']       = $id;
        $editrole         = $this->role_model->get($id);
        if (empty($editrole)) {
            access_denied();
        }
        $data['editrole'] = $editrole;
        $data['name']     = $editrole["name"];

        $name_rules = array(
            'required',
            array('check_exists', array($this->role_model, 'valid_check_exists')),
        );
        if ($this->input->server('REQUEST_METHOD') == 'POST' && $this->is_superadmin_role($id)) {
            // the Super Admin role cannot be renamed
            access_denied();
        }
        $name_rules[] = array('valid_role_name', array($this, '_valid_role_name'));
        $this->form_validation->set_rules(
            'name',
            $this->lang->line('name'),
            $name_rules
        );
        if ($this->form_validation->run() == false) {
            $listroute         = $this->role_model->get();
            $data['listroute'] = $listroute;
            $this->load->view('layout/header');
            $this->load->view('admin/roles/edit', $data);
            $this->load->view('layout/footer');
        } else {
            $data = array(
                'id'   => $id,
                'name' => $this->input->post('name'),
            );
            $this->role_model->add($data);
            $this->session->set_flashdata('msg', '<div class="alert alert-success text-left">' . $this->lang->line('success_message') . '</div>');
            redirect('admin/roles/index');
        }
    }

    public function delete($id)
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }
        $data['title'] = 'Fees Master List';
        $role          = $this->role_model->get($id);
        // system roles (incl. Super Admin) cannot be deleted
        if (empty($role) || !empty($role['is_system']) || $this->is_superadmin_role($id)) {
            access_denied();
        }
        $this->role_model->remove($id);
        redirect('admin/roles/index');
    }
}
