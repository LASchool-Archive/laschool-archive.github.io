jQuery(document).ready(function() {                    jQuery('#oscitas-restabs-1-useful-info-63150').tabdrop({'text': '<i class="res_tab_icon"></i>Más'});            var tabHashId = window.location.hash.substr(1);
            if (tabHashId) {
                jQuery('#oscitas-restabs-1-useful-info-63150 a[href="#'+tabHashId+'"]').tab('show');
            }});