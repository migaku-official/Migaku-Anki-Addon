$('head').append(`<link rel="stylesheet" href="${inplace_editor_css_path}" type="text/css" />`);

function encode_b64(str) {
    return btoa(encodeURIComponent(str).replace(/%([0-9A-F]{2})/g,
        function toSolidBytes(match, p1) {
            return String.fromCharCode('0x' + p1);
    }));
}

function decode_b64(str) {
    return decodeURIComponent(atob(str).split('').map(function(c) {
        return '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2);
    }).join(''));
}

function editable_field_activated() {
    if (this.classList.contains('editable-field-active')) {
        return;
    }

    this.classList.toggle('editable-field-active');

    const content = decode_b64(this.getAttribute('data-content'));

    this.setAttribute('contenteditable', 'true');
    this.innerHTML = content;

    this.focus();
}

function editable_field_deactivated() {
    if (!this.classList.contains('editable-field-active')) {
        return;
    }

    this.setAttribute('contenteditable', 'false');
    this.classList.remove('editable-field-active');

    const is_empty = this.innerHTML.trim() === '';
    this.classList.toggle('editable-field-empty', is_empty);

    const field_name = this.getAttribute('data-field-name');

    const new_content = this.innerHTML;
    const new_content_b64 = encode_b64(new_content);
    this.setAttribute('data-content', new_content_b64);

    const should_reload =
        (this.parentElement &&                                   // Field with syntax
         this.parentElement.classList.contains('field') &&
         (new_content.includes('[') || new_content.includes('{'))) ||
        new_content.includes('[sound:') ||                       // Sound
        new_content.match(/\{\{c\d+::.*?\}\}/g);                 // Cloze

    const should_reload_str = should_reload ? 'true' : 'false';

    pycmd(`inplace-edit-submit|${this.getAttribute('data-note-id')}|${field_name}|${new_content_b64}|${should_reload_str}`);
}

function editable_field_on_keydown(e) {
    if (e.ctrlKey && e.key === 'Enter') {
        e.preventDefault();
        this.blur();
    }
    else if (e.key === 'F2' || e.key == 'F4') {
        e.preventDefault();
        this.setAttribute('contenteditable', 'false');
        this.classList.remove('editable-field-active');

        const new_content = this.innerHTML;
        const new_content_b64 = encode_b64(new_content);

        const command = e.key === 'F2' ? 'inplace-edit-syntax-add' : 'inplace-edit-syntax-remove';

        const field_name = this.getAttribute('data-field-name');

        pycmd(`${command}|${this.getAttribute('data-note-id')}|${field_name}|${new_content_b64}`);
    }
    else if (e.ctrlKey && e.key.toLowerCase() === 'v') {
        e.preventDefault();
        pycmd('inplace-paste');
    }
}

// Runs in the queue that shows Anki's cards, where an error would stop every card after it. So this does not use $, which
// a card's script can replace, and leaves out an element of a template that has the class but no field name.
function init_editable_fields() {
    document.querySelectorAll('.editable-field[data-field-name]').forEach((field) => {
        const field_name = field.getAttribute('data-field-name');
        const field_name_css_string_safe = field_name.replace(/"/g, '\\"');
        field.style.setProperty('--field-name', `"${field_name_css_string_safe}"`);

        const is_empty = field.innerHTML.trim() === '';
        field.classList.toggle('editable-field-empty', is_empty);

        field.addEventListener('dblclick', editable_field_activated);
        field.addEventListener('blur', editable_field_deactivated);
        field.addEventListener('keydown', editable_field_on_keydown);
        field.addEventListener('paste', editable_field_on_paste);
    });
}

// Pastes that do not go through the Ctrl+V handling above, such as Cmd+V on macOS
function editable_field_on_paste(e) {
    if (paste_into_syntax(e.clipboardData.getData('text/html'), e.clipboardData.getData('text/plain'))) {
        e.preventDefault();
    }
}

// The card only reads a word's syntax when its brackets hold a single line of plain text, so that is what goes in.
// An image is never part of syntax, so it is the user's own and stays. Returns whether the paste was handled.
function paste_into_syntax(html, text) {
    if (!text || /<img\b/i.test(html) || !is_selection_in_syntax()) {
        return false;
    }

    // A space at either end can separate two readings, an empty line there cannot.
    const lines = text.split(/[\r\n]+/).filter((line) => line.trim() !== '');
    return document.execCommand('insertText', false, lines.join(' ').replace(/\s+/g, ' ') || ' ');
}

// Whether the selection is in the brackets right after a word, such as "査[cha2;v]", "(xin chào)[...]" or "l'[...]"
function is_selection_in_syntax() {
    const field = document.querySelector('.editable-field-active');
    if (!field || !window.getSelection().rangeCount) {
        return false;
    }

    const selection = window.getSelection().getRangeAt(0);
    const before = document.createRange();
    before.selectNodeContents(field);
    const after = before.cloneRange();
    before.setEnd(selection.startContainer, selection.startOffset);
    after.setStart(selection.endContainer, selection.endOffset);

    // A word and its brackets are on one line, with nothing but formatting between them.
    const content = before.cloneContents();
    content.querySelectorAll(':not(a, b, code, em, font, i, mark, s, small, span, strike, strong, sub, sup, u)').forEach((element) => {
        element.before('\n');
        element.after('\n');
    });
    return /[\p{L}\p{M}\p{N}%％℃)'’.]\[[^\[\]]*$/u.test(content.textContent) && /^[^\[\]]*\]/.test(after.toString());
}

function inplace_pasteHTML(html, internal, ext, text) {
    if (paste_into_syntax(html, text)) {
        return;
    }

    if (!ext){
        html = html.replace(/<((?!img)[^>])+?>/g, '');
    }

    document.execCommand('inserthtml', false, html);
}
