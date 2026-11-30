<?php

if (!defined('BASEPATH')) {
    exit('No direct script access allowed');
}

/**
 * Upload validation + safe file naming for student/parent portal uploads
 * (online exam attachments, homework submissions, leave documents, timeline documents).
 *
 * - extension must be in the allow list (filetypes table or config/app-config.php file_validate)
 *   and never in the executable/active-content deny list below;
 * - the client MIME type must be in the allow list, and the content-sniffed MIME type
 *   (finfo) must not be an executable/active-content type;
 * - size limit from the same source;
 * - stored name is random: "<time>-<random hex>!<sanitised original name>" (the part after "!"
 *   is what Media_storage::filedownload() offers as download name, as before).
 */
class Portal_upload
{
    public $CI;
    public $error = '';

    private $denied_extensions = array(
        'php', 'php3', 'php4', 'php5', 'php7', 'php8', 'phtml', 'pht', 'phps', 'phar', 'inc',
        'cgi', 'pl', 'py', 'rb', 'sh', 'bash', 'asp', 'aspx', 'jsp', 'jspx', 'cfm', 'exe', 'com',
        'bat', 'cmd', 'dll', 'msi', 'js', 'mjs', 'html', 'htm', 'xhtml', 'shtml', 'svg', 'svgz',
        'xml', 'htaccess', 'htpasswd', 'ini', 'swf', 'hta', 'vbs', 'ps1', 'jar',
    );

    private $denied_mimes = array(
        'text/x-php', 'application/x-php', 'application/x-httpd-php', 'application/x-httpd-php-source',
        'text/html', 'application/xhtml+xml', 'image/svg+xml', 'application/javascript', 'text/javascript',
        'application/x-sh', 'text/x-shellscript', 'application/x-executable', 'application/x-elf',
        'application/x-dosexec', 'text/x-perl', 'text/x-python',
    );

    public function __construct()
    {
        $this->CI = &get_instance();
    }

    /**
     * @param array  $file   one file: array('name','type','tmp_name','error','size')
     * @param string $source 'filetypes' (DB setting) or 'config' (app-config file_validate)
     * @return bool  true when valid; on failure $this->error holds a language line
     */
    public function validate($file, $source = 'filetypes')
    {
        $this->error = '';
        if (empty($file) || !isset($file['name'], $file['tmp_name']) || $file['name'] === '') {
            $this->error = $this->line('file_type_extension_error_uploading');
            return false;
        }
        if (!empty($file['error']) || !is_uploaded_file($file['tmp_name'])) {
            $this->error = $this->line('file_type_extension_error_uploading');
            return false;
        }

        list($allowed_extension, $allowed_mime_type, $max_size) = $this->rules($source);

        $ext         = strtolower(pathinfo($file['name'], PATHINFO_EXTENSION));
        $client_mime = strtolower(trim((string) $file['type']));
        $size        = filesize($file['tmp_name']);

        if ($ext === '' || in_array($ext, $this->denied_extensions, true) || !in_array($ext, $allowed_extension, true)) {
            $this->error = $this->line('extension_not_allowed');
            return false;
        }
        if (!in_array($client_mime, $allowed_mime_type, true)) {
            $this->error = $this->line('file_type_not_allowed');
            return false;
        }
        if (function_exists('finfo_open')) {
            $finfo = finfo_open(FILEINFO_MIME_TYPE);
            $real  = $finfo ? strtolower((string) finfo_file($finfo, $file['tmp_name'])) : '';
            if ($finfo) {
                finfo_close($finfo);
            }
            if ($real !== '' && in_array($real, $this->denied_mimes, true)) {
                $this->error = $this->line('file_type_not_allowed');
                return false;
            }
        }
        if (!$size || ($max_size > 0 && $size > $max_size)) {
            $this->error = $this->line('file_size_shoud_be_less_than') . number_format($max_size / 1048576, 2) . " MB";
            return false;
        }
        return true;
    }

    /**
     * Random stored file name that keeps a sanitised copy of the original name after "!".
     */
    public function safe_name($original_name)
    {
        $base = basename(str_replace('\\', '/', (string) $original_name));
        $ext  = strtolower(pathinfo($base, PATHINFO_EXTENSION));
        $stem = pathinfo($base, PATHINFO_FILENAME);
        $stem = preg_replace('/[^A-Za-z0-9._-]+/', '_', $stem);
        $stem = trim(str_replace('.', '_', $stem), '_');
        if ($stem === '') {
            $stem = 'file';
        }
        $stem = substr($stem, 0, 80);
        $ext  = preg_replace('/[^a-z0-9]/', '', $ext);
        return time() . '-' . bin2hex(random_bytes(8)) . '!' . $stem . ($ext !== '' ? '.' . $ext : '');
    }

    /**
     * Validates and moves one uploaded file into $directory. Returns the stored name or false.
     */
    public function store($file, $directory, $source = 'filetypes')
    {
        if (!$this->validate($file, $source)) {
            return false;
        }
        $name = $this->safe_name($file['name']);
        $dir  = rtrim($directory, '/') . '/';
        if (!is_dir($dir)) {
            @mkdir($dir, 0755, true);
        }
        if (!move_uploaded_file($file['tmp_name'], $dir . $name)) {
            $this->error = $this->line('file_type_extension_error_uploading');
            return false;
        }
        return $name;
    }

    /**
     * Picks element $index from a multi-file $_FILES entry (name[]/type[]/...).
     */
    public function pick($files, $index)
    {
        $file = array();
        foreach (array('name', 'type', 'tmp_name', 'error', 'size') as $key) {
            $file[$key] = (isset($files[$key]) && is_array($files[$key]) && isset($files[$key][$index])) ? $files[$key][$index] : null;
        }
        return $file;
    }

    private function rules($source)
    {
        if ($source == 'config') {
            $this->CI->config->load('app-config');
            $cfg  = $this->CI->config->item('file_validate');
            $exts = array_map('strtolower', array_map('trim', (array) $cfg['allowed_extension']));
            // 'application/octet-stream' in the config list would allow any content; not accepted here
            $mime = array_diff(array_map('strtolower', array_map('trim', (array) $cfg['allowed_mime_type'])), array('application/octet-stream'));
            $size = (int) $cfg['upload_size'];
            return array(array_values(array_unique($exts)), array_values($mime), $size);
        }
        $this->CI->load->model('filetype_model');
        $result = $this->CI->filetype_model->get();
        $exts   = array_map('trim', array_map('strtolower', explode(',', (string) $result->file_extension)));
        $mime   = array_map('trim', array_map('strtolower', explode(',', (string) $result->file_mime)));
        return array($exts, $mime, (int) $result->file_size);
    }

    private function line($key)
    {
        $line = $this->CI->lang->line($key);
        return $line ? $line : $key;
    }
}
