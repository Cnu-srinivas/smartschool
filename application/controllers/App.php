<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class App extends MY_Controller
{

    public function __construct()
    {
        parent::__construct();
        $this->load->model('setting_model');
        $this->load->library('customlib');
    }

    public function index()
    {
        if ($this->input->server('REQUEST_METHOD') == 'POST') {

            $setting_result = $this->setting_model->getSetting();

            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(200)
                ->set_output(json_encode(array(
                    'url'                      => $setting_result->mobile_api_url,
                    'site_url'                 => site_url(),
                    'app_logo'                 => $setting_result->app_logo,
                    'app_primary_color_code'   => $setting_result->app_primary_color_code,
                    'app_secondary_color_code' => $setting_result->app_secondary_color_code,
                    'lang_code'                => $setting_result->language_code,
                    'app_ver'                  => $this->customlib->getAppVersion(),
                    'languages'                => $setting_result->activelanguage2,
                )));
        } else {
            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(405)
                ->set_output(json_encode(array(
                    'error' => "Method Not Allowed",
                )));
        }
    }

    public function zoom()
    {
        // This endpoint used to call the Zoom API with a bearer token written
        // in the source code and without any login. It is now restricted to
        // the Super Admin and the token must come from configuration
        // ($config['zoom_api_token'], not set by default). Zoom has retired
        // the JWT API this relied on, so it normally reports "not configured".
        $admin = $this->session->userdata('admin');
        if (empty($admin) || !isset($admin['roles']) || !is_array($admin['roles']) || !array_key_exists('Super Admin', $admin['roles'])) {
            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(403)
                ->set_output(json_encode(array('error' => 'Forbidden')));
        }

        $token = trim((string) $this->config->item('zoom_api_token'));
        if ($token === '') {
            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(503)
                ->set_output(json_encode(array('error' => 'Zoom API is not configured')));
        }

        $curl = curl_init();

        curl_setopt_array($curl, array(
            CURLOPT_URL            => "https://api.zoom.us/v2/users?status=active&page_size=30&page_number=1",
            CURLOPT_RETURNTRANSFER => true,
            CURLOPT_ENCODING       => "",
            CURLOPT_MAXREDIRS      => 10,
            CURLOPT_TIMEOUT        => 30,
            CURLOPT_HTTP_VERSION   => CURL_HTTP_VERSION_1_1,
            CURLOPT_CUSTOMREQUEST  => "GET",
            CURLOPT_HTTPHEADER     => array(
                "authorization: Bearer " . $token,
                "content-type: application/json",
            ),
        ));

        $response = curl_exec($curl);
        $err      = curl_error($curl);

        curl_close($curl);

        if ($err) {
            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(502)
                ->set_output(json_encode(array('error' => 'Zoom API request failed')));
        }
        return $this->output
            ->set_content_type('application/json')
            ->set_output($response);
    }

    public function admin()
    {
        if ($this->input->server('REQUEST_METHOD') == 'POST') {

            $setting_result = $this->setting_model->getSetting();

            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(200)
                ->set_output(json_encode(array(
                    'url'                      => $setting_result->admin_mobile_api_url,
                    'site_url'                 => site_url(),
                    'app_logo'                 => $setting_result->app_logo,
                    'app_primary_color_code'   => $setting_result->admin_app_primary_color_code,
                    'app_secondary_color_code' => $setting_result->admin_app_secondary_color_code,
                    'lang_code'                => $setting_result->language_code,
                    'app_ver'                  => $this->customlib->getAppVersion(),
                    'languages'                => $setting_result->activelanguage2,
                )));
        } else {
            return $this->output
                ->set_content_type('application/json')
                ->set_status_header(405)
                ->set_output(json_encode(array(
                    'error' => "Method Not Allowed",
                )));
        }
    }

}
