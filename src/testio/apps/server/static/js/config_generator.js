const form = document.querySelector('#config-form');
const cases = document.querySelector('#test-cases-container');
const preview = document.querySelector('#json-preview');
const language = document.querySelector('#language');
const path = document.querySelector('#path');
const run = document.querySelector('#run_command');
const compile = document.querySelector('#compile_command');
const check = document.querySelector('#check-btn');
const status = document.querySelector('#status');
const error = document.querySelector('#error');

const hints = {
    exact: 'Spaces and blank lines matter. Trailing newlines are ignored.',
    ignore_whitespace: 'Compare words in order, ignoring the amount and type of whitespace between them.',
    float_tolerance: 'Compare numbers within the absolute tolerance. Separate values with whitespace. Other words must match.',
    unordered: 'Ignore line order and blank lines. Repeated lines still count.',
    use_regex: 'Use a Python regular expression that matches the entire output.',
};

function field(card, name) {
    return card.querySelector(`[name="${name}"]`);
}

function lines(text) {
    return text === '' ? [] : text.split('\n');
}

function readTest(card) {
    const mode = field(card, 'match').value;
    const numeric = mode === 'float_tolerance';
    const tolerance = field(card, 'tolerance');
    tolerance.disabled = !numeric;
    tolerance.parentElement.hidden = !numeric;
    card.querySelector('.hint').textContent = hints[mode];
    const timeout = field(card, 'timeout');
    timeout.setCustomValidity(timeout.valueAsNumber <= 0 ? 'Use a positive timeout.' : '');

    const test = {
        input: lines(field(card, 'input').value),
        output: lines(field(card, 'output').value),
        timeout: timeout.valueAsNumber,
    };
    if (numeric) test.float_tolerance = tolerance.valueAsNumber;
    else if (mode !== 'exact') test[mode] = true;
    if (field(card, 'interleaved').checked) test.interleaved = true;
    return test;
}

function update() {
    const config = {path: path.value.trim()};
    if (run.value.trim()) config.run_command = run.value.trim();
    if (compile.value.trim()) config.compile_command = compile.value.trim();
    run.setCustomValidity(config.run_command || config.compile_command ? '' : 'Enter a run or compile command.');
    config.tests = Array.from(cases.children, readTest);
    preview.textContent = JSON.stringify(config, null, 2);
    status.textContent = 'Check validates this draft on the server without running or saving it.';
    error.textContent = '';
}

function renumber() {
    document.querySelector('#test-count').textContent = cases.childElementCount;
    Array.from(cases.children).forEach((card, index) => {
        const name = `Test ${index + 1}`;
        card.querySelector('h3').textContent = name;
        card.setAttribute('aria-label', name);
        const remove = card.querySelector('.remove');
        remove.setAttribute('aria-label', 'Remove ' + name);
        remove.disabled = cases.childElementCount === 1;
    });
    update();
}

function addTest(source = null, focus = true) {
    const card = document.querySelector('#case-template').content.firstElementChild.cloneNode(true);
    if (source) {
        for (const control of source.querySelectorAll('[name]')) {
            const copy = field(card, control.name);
            if (control.type === 'checkbox') copy.checked = control.checked;
            else copy.value = control.value;
        }
        source.after(card);
    } else {
        cases.append(card);
    }
    card.querySelector('.duplicate').addEventListener('click', () => addTest(card));
    card.querySelector('.remove').addEventListener('click', () => {
        const neighbor = card.nextElementSibling || card.previousElementSibling;
        card.remove();
        renumber();
        field(neighbor, 'input').focus();
    });
    renumber();
    if (focus) field(card, 'input').focus();
}

document.querySelector('#add-test-btn').addEventListener('click', () => addTest());
document.querySelector('#reset-btn').addEventListener('click', () => {
    if (!confirm('Clear these tests and restore the Python preset?')) return;
    form.reset();
    cases.replaceChildren();
    addTest(null, false);
    language.focus();
});

language.addEventListener('change', () => {
    const preset = language.selectedOptions[0].dataset;
    if (language.value === 'custom') return;
    if (/^solution(\.[a-z]+)?$/.test(path.value)) path.value = 'solution' + preset.extension;
    run.value = preset.run;
    compile.value = preset.compile;
    update();
});
form.addEventListener('input', event => {
    if (event.target === run || event.target === compile) language.value = 'custom';
    update();
});

// Never apply an asynchronous response to a different draft.
form.addEventListener('submit', async event => {
    event.preventDefault();
    const draft = preview.textContent;
    check.disabled = true;
    status.textContent = 'Checking configuration…';
    error.textContent = '';
    try {
        const result = await fetch('/api/config/validate', {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: draft,
        });
        if (result.status === 401) throw new Error('Session expired. Download your draft before signing in again.');
        if (!result.ok) throw new Error(await responseErrorMessage(result, 'Could not validate this suite.'));
        if (draft === preview.textContent) status.textContent = 'Configuration passed the server checks.';
    } catch (reason) {
        if (draft === preview.textContent) {
            status.textContent = '';
            error.textContent = reason.message;
        }
    } finally {
        check.disabled = false;
    }
});

document.querySelector('#copy-btn').addEventListener('click', async () => {
    if (!form.reportValidity()) return;
    const draft = preview.textContent;
    try {
        await navigator.clipboard.writeText(draft);
        if (draft === preview.textContent) status.textContent = 'JSON copied.';
    } catch {
        const range = document.createRange();
        range.selectNodeContents(preview);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        status.textContent = 'JSON selected. Use your browser’s copy command.';
    }
});

document.querySelector('#download-btn').addEventListener('click', () => {
    if (!form.reportValidity()) return;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([preview.textContent + '\n'], {type: 'application/json'}));
    link.download = 'config.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    status.textContent = 'Download requested for config.json.';
});

addTest(null, false);
