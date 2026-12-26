import { pointsSummary } from './points.js';

const form = document.querySelector('#exam-form');
const monitor = document.querySelector('#monitor');
const error = document.querySelector('#error');

async function request(url, options) {
    const response = await teacherFetch(url, options);
    if (!response.ok) throw new Error(await responseErrorMessage(response, 'Could not complete the request.'));
    return response.json();
}

form?.addEventListener('submit', async event => {
    event.preventDefault();
    const start = document.querySelector('#start-exam-btn');
    const picker = document.querySelector('#config-file');
    const file = picker.files[0];
    if (!file || start.disabled) return;
    start.disabled = picker.disabled = true;
    error.textContent = '';
    try {
        const text = await file.text();
        // Check the file is a single JSON value, then send the original text
        // so numeric input and output lines keep their precision.
        JSON.parse(text);
        const session = await request('/api/exam/create_session', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: '{"config_data":' + text + '}',
        });
        window.location.assign('/exam?session=' + encodeURIComponent(session.session_id));
    } catch (reason) {
        error.textContent = reason instanceof SyntaxError
            ? 'The file is not valid JSON. Check the contents and try again.'
            : reason.message;
        start.disabled = picker.disabled = false;
    }
});

function renderRows(submissions) {
    const body = document.querySelector('#results');
    body.replaceChildren();
    for (const student of submissions) {
        const row = body.insertRow();
        const tests = student.test_summary;
        row.insertCell().textContent = student.student_id;
        row.insertCell().textContent = tests.passed + ' / ' + tests.total;
        row.insertCell().textContent = student.score == null
            ? 'Ungraded' : student.score.toFixed(2) + '%' + pointsSummary(tests);
        row.insertCell().textContent = new Date(student.submitted_at).toLocaleString();
    }
}

if (monitor) {
    const id = encodeURIComponent(monitor.dataset.session);
    const refresh = document.querySelector('#refresh-btn');
    const end = document.querySelector('#end-btn');
    const url = document.querySelector('#student-url');
    const status = document.querySelector('#results-status');
    url.value = new URL(url.value, window.location.origin).href;

    document.querySelector('#copy-url-btn').addEventListener('click', async () => {
        const feedback = document.querySelector('#copy-status');
        try {
            await navigator.clipboard.writeText(url.value);
            feedback.textContent = 'Student link copied.';
        } catch {
            url.select();
            feedback.textContent = 'Link selected. Use your browser’s copy command.';
        }
    });

    let timer;
    function markEnded() {
        clearTimeout(timer);
        end.hidden = true;
        document.querySelector('.share').hidden = true;
        const state = document.querySelector('#session-status');
        state.textContent = 'Ended';
        state.classList.remove('live');
    }

    async function refreshResults() {
        clearTimeout(timer);
        refresh.disabled = true;
        error.textContent = '';
        try {
            const report = await request('/api/export/session/' + id, {cache: 'no-store'});
            if (!report.session_info.is_active) markEnded();
            document.querySelector('#submissions-count').textContent = '(' + report.submissions.length + ')';
            renderRows(report.submissions);
            const summary = report.submissions.length ? '' : 'No submissions yet. ';
            status.textContent = summary + (end.hidden ? 'This exam has ended.' : 'Updates every 10 seconds.');
        } catch (reason) {
            error.textContent = reason.message;
            status.textContent = 'Results could not be updated. Refresh to try again.';
        } finally {
            refresh.disabled = false;
            if (!end.hidden) timer = setTimeout(refreshResults, 10000);
        }
    }

    end.addEventListener('click', async () => {
        if (!confirm('End this exam? Students will no longer be able to submit.')) return;
        end.disabled = true;
        try {
            await request('/api/exam/end_session/' + id, {method: 'POST'});
            markEnded();
            await refreshResults();
        } catch (reason) {
            error.textContent = reason.message;
            end.disabled = false;
        }
    });

    refresh.addEventListener('click', refreshResults);
    refreshResults();
}
