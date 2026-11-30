<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

class Migrate extends CI_Controller
{

    public function index()
    {
        // Schema migrations change the database and must never be triggered
        // from the web: this controller only runs from the command line
        // (php index.php migrate). Web requests get a 404.
        if (!is_cli()) {
            show_404();
            return;
        }

        $this->load->library('migration');

        if ($this->migration->current() === false) {
            show_error($this->migration->error_string());
        } else {
            echo "Database updated successfully.";
        }
    }

}
