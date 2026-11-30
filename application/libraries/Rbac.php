<?php

defined('BASEPATH') or exit('No direct script access allowed');

class Rbac
{

    private $userRoles = array();
    protected $permissions;
    public $perm_category;
    public $CI;
    protected $is_superadmin = null;

    public function __construct()
    {

        $this->CI          = &get_instance();
        $this->permissions = array();
        $this->CI->config->load('mailsms');
        $this->perm_category = $this->CI->config->item('perm_category');
      
    }
 
    /**
     * True only when the logged-in staff member's role is flagged
     * roles.is_superadmin = 1 in the database. (Previously the bypass was
     * granted to any role whose NAME was "Super Admin", so a custom role
     * created with that name had full access.) Cached per request.
     */
    public function isSuperAdmin()
    {
        if ($this->is_superadmin !== null) {
            return $this->is_superadmin;
        }
        $this->is_superadmin = false;
        $admin               = $this->CI->session->userdata('admin');
        if (empty($admin) || empty($admin['roles']) || !is_array($admin['roles'])) {
            return false;
        }
        $role_id = $admin['roles'][key($admin['roles'])];
        $row     = $this->CI->db->select('is_superadmin')->where('id', (int) $role_id)->get('roles')->row();
        if ($row && (int) $row->is_superadmin === 1) {
            $this->is_superadmin = true;
        }
        return $this->is_superadmin;
    }

    public function hasPrivilege($category = null, $permission = null)
    {
        $roles            = $this->CI->customlib->getStaffRole();
        $role             = json_decode((string) $roles);
        if (empty($role)) {
            return false;
        }
        $logged_user_role = $role->name;

        if ($logged_user_role == 'Super Admin' && $this->isSuperAdmin()) {
            return true;
        }

        $admin = $this->CI->session->userdata('admin');

        $roles    = $admin['roles'];
        $role_key = key($roles);
        $role_id  = $roles[$role_key];

        $role_perm = $this->CI->rolepermission_model->getPermissionByRoleandCategory($role_id, trim($category));

        if ($role_perm) {
            if (array_key_exists($permission, $role_perm)) {
               return ($role_perm[$permission]);
            }

        }       

        return false;
    }

  
    public function module_permission($module_name)
    {
        $module_perm = $this->CI->Module_model->getPermissionByModulename($module_name);
        return $module_perm;
    }

    public function unautherized()
    {
        $this->CI->load->view('layout/header');
        $this->CI->load->view('unauthorized');
        $this->CI->load->view('layout/footer');
    }

}
