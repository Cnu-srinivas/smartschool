<?php
defined('BASEPATH') or exit('No direct script access allowed');
/*
 * CSRF helper for the legacy UI. Injected near the top of <head> (or before
 * </body>) of every full HTML page by application/core/MY_Output.php
 * (see docs/fixes/01-platform.md). It must not depend on jQuery being loaded.
 *  - adds the token to every same-origin jQuery AJAX POST (string or FormData
 *    body) and sends it as an X-CSRF-TOKEN header (read by MY_Security);
 *  - adds the X-CSRF-TOKEN header to same-origin fetch() POSTs;
 *  - appends a hidden token input to same-origin POST forms when they are
 *    submitted (including form.submit() called from script) if it is missing.
 */
?>
<script type="text/javascript" data-ss-csrf-script="1">
(function (w, d) {
    if (w.__ssCsrfInit) {
        return;
    }
    w.__ssCsrfInit = true;
    var tokenName = <?php echo json_encode((string) $csrf_token_name, JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT); ?>;
    var tokenHash = <?php echo json_encode((string) $csrf_hash, JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT); ?>;
    w.ssCsrf = {name: tokenName, hash: tokenHash};

    function isSameOrigin(url) {
        if (!url) {
            return true;
        }
        var a = d.createElement('a');
        a.href = url;
        if (!a.hostname) {
            return true;
        }
        var port = function (proto, p) {
            return p || (proto === 'https:' ? '443' : (proto === 'http:' ? '80' : ''));
        };
        return a.protocol === w.location.protocol &&
            a.hostname === w.location.hostname &&
            port(a.protocol, a.port) === port(w.location.protocol, w.location.port);
    }

    function addTokenToForm(form) {
        if (!form || !form.getAttribute || (form.getAttribute('method') || '').toLowerCase() !== 'post') {
            return;
        }
        if (!isSameOrigin(form.getAttribute('action'))) {
            return;
        }
        var existing = form.querySelector('input[name="' + tokenName + '"]');
        if (existing) {
            if (!existing.value) {
                existing.value = tokenHash;
            }
            return;
        }
        var input = d.createElement('input');
        input.type = 'hidden';
        input.name = tokenName;
        input.value = tokenHash;
        form.appendChild(input);
    }

    // Forms submitted by the user (capture phase: runs before page handlers
    // that serialize the form for AJAX).
    d.addEventListener('submit', function (e) {
        addTokenToForm(e.target);
    }, true);

    // Forms submitted from script with form.submit() (no submit event).
    if (w.HTMLFormElement && HTMLFormElement.prototype.submit) {
        var nativeSubmit = HTMLFormElement.prototype.submit;
        HTMLFormElement.prototype.submit = function () {
            addTokenToForm(this);
            return nativeSubmit.apply(this, arguments);
        };
    }

    // Forms already on the page (so $(form).serialize() includes the token).
    function scanForms() {
        var forms = d.getElementsByTagName('form');
        for (var i = 0; i < forms.length; i++) {
            addTokenToForm(forms[i]);
        }
    }
    if (d.readyState === 'loading') {
        d.addEventListener('DOMContentLoaded', scanForms);
    } else {
        scanForms();
    }

    // jQuery AJAX POSTs.
    function hookJquery(jq) {
        if (!jq || !jq.ajaxPrefilter || jq.__ssCsrfHooked) {
            return;
        }
        jq.__ssCsrfHooked = true;
        jq.ajaxPrefilter(function (options, originalOptions, jqXHR) {
            if (options.crossDomain || String(options.type || options.method || 'GET').toUpperCase() !== 'POST') {
                return;
            }
            try {
                jqXHR.setRequestHeader('X-CSRF-TOKEN', tokenHash);
            } catch (err) {
            }
            var data = options.data;
            var pair = encodeURIComponent(tokenName) + '=';
            if (w.FormData && data instanceof w.FormData) {
                if (!(data.has && data.has(tokenName))) {
                    data.append(tokenName, tokenHash);
                }
            } else if (data === undefined || data === null || data === '') {
                if (!/json/i.test(String(options.contentType || ''))) {
                    options.data = pair + encodeURIComponent(tokenHash);
                }
            } else if (typeof data === 'string') {
                if (!/json/i.test(String(options.contentType || '')) && data.indexOf(pair) === -1) {
                    options.data = data + '&' + pair + encodeURIComponent(tokenHash);
                }
            }
        });
    }
    hookJquery(w.jQuery);
    if (w.$ && w.$ !== w.jQuery) {
        hookJquery(w.$);
    }
    // jQuery is usually loaded after this script: hook every copy as soon as
    // it assigns itself to window.jQuery (pages load more than one copy).
    try {
        var currentJquery = w.jQuery;
        Object.defineProperty(w, 'jQuery', {
            configurable: true,
            enumerable: true,
            get: function () {
                return currentJquery;
            },
            set: function (value) {
                currentJquery = value;
                hookJquery(value);
            }
        });
    } catch (err) {
    }
    // Fallback if the property hook is not possible.
    d.addEventListener('DOMContentLoaded', function () {
        hookJquery(w.jQuery);
    });

    // fetch() POSTs (e.g. the Stripe checkout scripts send JSON bodies).
    if (w.fetch) {
        var nativeFetch = w.fetch;
        w.fetch = function (input, init) {
            try {
                var url = (typeof input === 'string') ? input : (input && input.url);
                var method = (init && init.method) || (input && typeof input !== 'string' && input.method) || 'GET';
                if (String(method).toUpperCase() === 'POST' && isSameOrigin(url)) {
                    init = init || {};
                    var headers = init.headers;
                    if (w.Headers && headers instanceof w.Headers) {
                        headers.set('X-CSRF-TOKEN', tokenHash);
                    } else if (Object.prototype.toString.call(headers) === '[object Array]') {
                        headers = headers.slice();
                        headers.push(['X-CSRF-TOKEN', tokenHash]);
                    } else {
                        var copy = {};
                        if (headers) {
                            for (var k in headers) {
                                if (Object.prototype.hasOwnProperty.call(headers, k)) {
                                    copy[k] = headers[k];
                                }
                            }
                        }
                        copy['X-CSRF-TOKEN'] = tokenHash;
                        headers = copy;
                    }
                    init.headers = headers;
                }
            } catch (err) {
            }
            return nativeFetch.call(w, input, init);
        };
    }
})(window, document);
</script>
