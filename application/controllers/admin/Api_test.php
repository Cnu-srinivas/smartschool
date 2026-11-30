<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

/**
 * Leftover developer test page. It used to call a method that does not exist
 * (ResourceQuota::getStaffLimit) and failed with a fatal error. It is now a
 * Super Admin only no-op that makes no call to the vendor SaaS API.
 */
class Api_test extends Admin_Controller
{

    public function __construct()
    {
        parent::__construct();
    }

    public function index()
    {
        if (!$this->rbac->hasPrivilege('superadmin', 'can_view')) {
            access_denied();
        }

        return $this->output
            ->set_content_type('application/json')
            ->set_output(json_encode(array('status' => 'disabled', 'message' => 'This test endpoint is disabled.')));
    }

}
