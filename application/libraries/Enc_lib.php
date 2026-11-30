<?php

class Enc_lib {

    public $pub_key = 'ss@pubkey';
    public $pvt_key = 'ss@pvtkey';

    function encrypt($string) {
        $output = false;
        $encrypt_method = "AES-256-CBC";
        $key = hash('sha256', $this->pvt_key);
        $iv = substr(hash('sha256', $this->pub_key), 0, 16);
        $output = base64_encode(openssl_encrypt($string, $encrypt_method, $key, 0, $iv));
        return $output;
    }

    function dycrypt($string) {
        $output = false;
        $encrypt_method = "AES-256-CBC";
        $key = hash('sha256', $this->pvt_key);
        $iv = substr(hash('sha256', $this->pub_key), 0, 16);
        $output = openssl_decrypt(base64_decode($string), $encrypt_method, $key, 0, $iv);
        return $output;
    }

    function passHashEnc($password) {
        $hashed_password = password_hash($password, PASSWORD_DEFAULT);
        return $hashed_password;
    }

    function passHashDyc($password, $encrypt_password) {
        $isPasswordCorrect = password_verify($password, $encrypt_password);
        return $isPasswordCorrect;
    }

    /**
     * Returns true when $value looks like a password_hash() result
     * (bcrypt / argon). Used to tell hashed from legacy plaintext values.
     */
    function isPassHash($value) {
        if (!is_string($value) || $value === '') {
            return false;
        }
        $info = password_get_info($value);
        return !empty($info['algo']);
    }

    /**
     * Cryptographically secure random password (random_int based).
     * Default alphabet avoids ambiguous characters (0/O, 1/l/I).
     */
    function generatePassword($length = 8, $alphabet = null) {
        if ($alphabet === null || $alphabet === '') {
            $alphabet = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
        }
        $length   = max(6, (int) $length);
        $max      = strlen($alphabet) - 1;
        $password = '';
        for ($i = 0; $i < $length; $i++) {
            $password .= $alphabet[random_int(0, $max)];
        }
        return $password;
    }

    /**
     * Single-use, time-stamped reset token: "<unix time>.<64 hex chars>".
     */
    function generateResetToken() {
        return time() . '.' . bin2hex(random_bytes(32));
    }

    /**
     * Validates the format of a token produced by generateResetToken()
     * and that it is not older than $max_age seconds.
     */
    function isResetTokenValid($token, $max_age = 7200) {
        if (!is_string($token) || !preg_match('/^([0-9]{9,11})\.[a-f0-9]{64}$/', $token, $m)) {
            return false;
        }
        $age = time() - (int) $m[1];
        return ($age >= 0 && $age <= $max_age);
    }

}
