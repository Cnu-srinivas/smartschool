<?php

defined('BASEPATH') or exit('No direct script access allowed');

/**
 * MY_Security
 *
 * Accepts the CSRF token from an "X-CSRF-TOKEN" request header when it is not
 * present in the POST body. This lets same-origin AJAX requests that send a
 * JSON body (e.g. the Stripe checkout scripts) pass the stock CodeIgniter
 * CSRF check. A cross-site page cannot set custom request headers without a
 * CORS pre-flight, so the header is as good as the form field.
 */
class MY_Security extends CI_Security
{

    public function csrf_verify()
    {
        if (isset($_SERVER['REQUEST_METHOD']) && strtoupper($_SERVER['REQUEST_METHOD']) === 'POST'
            && !isset($_POST[$this->_csrf_token_name])
            && isset($_SERVER['HTTP_X_CSRF_TOKEN']) && is_string($_SERVER['HTTP_X_CSRF_TOKEN'])
            && $_SERVER['HTTP_X_CSRF_TOKEN'] !== '') {
            $_POST[$this->_csrf_token_name] = $_SERVER['HTTP_X_CSRF_TOKEN'];
        }

        return parent::csrf_verify();
    }

}
