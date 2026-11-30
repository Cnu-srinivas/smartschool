<?php

defined('BASEPATH') or exit('No direct script access allowed');

/**
 * MY_Output
 *
 * Adds the CSRF helper script (views/partial/csrf_script.php) to every full
 * HTML page rendered through the Output class (admin panel, student/parent
 * panel, login pages, front CMS themes, installer, print pages), just before
 * the closing </body> tag. The script makes the legacy jQuery/AJAX code send
 * the CSRF token so that $config['csrf_protection'] can stay enabled.
 *
 * Nothing is added to JSON/other responses, to HTML fragments without a
 * </body> tag, or when CSRF protection is disabled.
 */
class MY_Output extends CI_Output
{

    public function _display($output = '')
    {
        if ($output === '') {
            $this->final_output = $this->add_csrf_script($this->final_output);
        } else {
            $output = $this->add_csrf_script($output);
        }
        parent::_display($output);
    }

    protected function add_csrf_script($html)
    {
        if (!is_string($html) || $html === '' || config_item('csrf_protection') !== true || is_cli()) {
            return $html;
        }

        if (!$this->is_html_response()) {
            return $html;
        }

        // Only complete pages (not HTML fragments returned to AJAX calls).
        $body_end = strripos($html, '</body>');
        if ($body_end === false || strpos($html, 'data-ss-csrf-script') !== false) {
            return $html;
        }

        // Insert as early as possible so that inline scripts which fire AJAX
        // while the page is still loading are covered: right after the
        // <meta charset> tag if there is one in <head>, else right after
        // <head>, else just before </body>.
        $pos      = $body_end;
        $head_end = stripos($html, '</head>');
        if ($head_end !== false && preg_match('/<meta\b[^>]*charset[^>]*>/i', $html, $m, PREG_OFFSET_CAPTURE) && $m[0][1] < $head_end) {
            $pos = $m[0][1] + strlen($m[0][0]);
        } elseif ($head_end !== false && preg_match('/<head\b[^>]*>/i', $html, $m, PREG_OFFSET_CAPTURE) && $m[0][1] < $head_end) {
            $pos = $m[0][1] + strlen($m[0][0]);
        }

        if (!class_exists('CI_Controller', false)) {
            return $html;
        }
        $CI = &get_instance();
        if (!isset($CI->security) || !isset($CI->load)) {
            return $html;
        }

        $script = $CI->load->view('partial/csrf_script', array(
            'csrf_token_name' => $CI->security->get_csrf_token_name(),
            'csrf_hash'       => $CI->security->get_csrf_hash(),
        ), true);

        return substr($html, 0, $pos) . $script . substr($html, $pos);
    }

    protected function is_html_response()
    {
        if (stripos((string) $this->mime_type, 'html') === false) {
            return false;
        }
        // A controller may have sent its own Content-Type header with header().
        foreach (headers_list() as $header) {
            if (stripos($header, 'Content-Type:') === 0 && stripos($header, 'html') === false) {
                return false;
            }
        }
        return true;
    }

}
