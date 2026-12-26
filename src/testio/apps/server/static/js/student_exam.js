// Student Exam Page JavaScript

const studentIdInput = document.getElementById('student-id-input');
const codeEditor = document.getElementById('code-editor');
const testCodeBtn = document.getElementById('test-code-btn');
const submitCodeBtn = document.getElementById('submit-code-btn');
const resultsSection = document.getElementById('results-section');
const testResultsContainer = document.getElementById('test-results-container');
const submissionModal = document.getElementById('submission-modal');
const cancelSubmitBtn = document.getElementById('cancel-submit-btn');
const confirmSubmitBtn = document.getElementById('confirm-submit-btn');

const progress = document.getElementById('exam-progress');
const error = document.getElementById('exam-error');

// ---------------------------------------------------------------------------
// Joining: the first test/submission claims the student ID for this browser
// and stores the token the server returns. The final submission must carry
// that token, so nobody else can submit under the same ID.
// ---------------------------------------------------------------------------

const TOKEN_STORAGE_KEY = 'testio-exam-' + SESSION_ID;

function loadJoin() {
    try {
        const saved = JSON.parse(localStorage.getItem(TOKEN_STORAGE_KEY) || 'null');
        if (saved && typeof saved.studentId === 'string' && typeof saved.token === 'string') {
            return saved;
        }
    } catch (e) {
        // Storage unavailable or corrupted: treat as not joined.
    }
    return null;
}

function saveJoin(studentId, token) {
    try {
        localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify({ studentId, token }));
    } catch (e) {
        // Private mode etc.: the token then lives only in memory.
    }
    joined = { studentId, token };
}

let joined = loadJoin();
if (joined) {
    studentIdInput.value = joined.studentId;
    studentIdInput.disabled = true;
}

async function errorMessage(response, fallback) {
    try {
        const data = await response.json();
        if (typeof data.detail === 'string') return data.detail;
        if (Array.isArray(data.detail) && data.detail.length && data.detail[0].msg) {
            return data.detail.map(item => item.msg).join('; ');
        }
    } catch (e) {
        // Not JSON.
    }
    return fallback;
}

async function ensureJoined(studentId) {
    if (joined && joined.studentId === studentId) {
        return joined.token;
    }
    const response = await fetch('/api/exam/join', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: SESSION_ID, student_id: studentId })
    });
    if (!response.ok) {
        throw new Error(await errorMessage(response, 'Could not join the exam'));
    }
    const data = await response.json();
    saveJoin(data.student_id, data.student_token);
    studentIdInput.value = data.student_id;
    studentIdInput.disabled = true;
    return data.student_token;
}

function ready() {
    error.textContent = '';
    if (!studentIdInput.value.trim()) {
        error.textContent = 'Enter your student ID.';
        studentIdInput.focus();
        return false;
    }
    if (!codeEditor.value.trim()) {
        error.textContent = 'Write or paste your code first.';
        codeEditor.focus();
        return false;
    }
    return true;
}

testCodeBtn.addEventListener('click', () => {
    if (ready()) runCode(false);
});
submitCodeBtn.addEventListener('click', () => {
    if (ready()) submissionModal.showModal();
});
cancelSubmitBtn.addEventListener('click', () => submissionModal.close());
confirmSubmitBtn.addEventListener('click', () => {
    submissionModal.close();
    runCode(true);
});
codeEditor.addEventListener('input', () => {
    resultsSection.hidden = true;
    progress.textContent = 'You can submit a final answer only once.';
    error.textContent = '';
});

async function runCode(final) {
    const studentId = studentIdInput.value.trim();
    const endpoint = final ? '/api/exam/submit_code' : '/api/exam/test_code';
    let submitted = false;
    testCodeBtn.disabled = submitCodeBtn.disabled = true;
    studentIdInput.readOnly = codeEditor.readOnly = true;
    resultsSection.hidden = true;
    progress.textContent = final ? 'Submitting…' : 'Running tests…';
    try {
        const token = await ensureJoined(studentId);
        const response = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: SESSION_ID,
                student_id: studentId,
                student_token: token,
                code: codeEditor.value
            })
        });
        if (!response.ok) {
            throw new Error(await errorMessage(response, 'Could not grade your code.'));
        }
        const result = await response.json();
        submitted = final;
        if (submitted) submitCodeBtn.textContent = 'Submitted';
        progress.textContent = (submitted ? 'Final answer submitted. ' : 'Test run complete. ')
            + result.passed_tests + ' of ' + result.total_tests + ' tests passed.';
        displayTestResults(result);
    } catch (reason) {
        progress.textContent = '';
        error.textContent = reason.message;
    } finally {
        testCodeBtn.disabled = submitCodeBtn.disabled = submitted;
        studentIdInput.readOnly = codeEditor.readOnly = submitted;
    }
}

function displayTestResults(result) {
    const score = document.createElement('div');
    score.className = 'score-display';
    const value = document.createElement('span');
    value.className = 'score-value';
    value.textContent = result.score + '%';
    score.append(value, result.passed_tests + ' / ' + result.total_tests + ' tests passed');
    testResultsContainer.replaceChildren(score);

    if (result.compile_error) {
        const compileBox = document.createElement('pre');
        compileBox.className = 'compile-error';
        compileBox.textContent = result.compile_error;
        testResultsContainer.append(compileBox);
    }

    (result.test_results || []).forEach((test, index) => {
        const name = test.result_name || test.result;
        const passed = name === 'MATCH' || name === 'ComparisonResult.MATCH';
        const row = document.createElement('div');
        row.className = 'result-card';
        const status = document.createElement('span');
        status.className = passed ? 'passed' : 'failed';
        status.textContent = passed ? 'Passed' : describeFailure(name);
        row.append('Test ' + (index + 1), status);
        testResultsContainer.append(row);
    });
    resultsSection.hidden = false;
    resultsSection.scrollIntoView({ block: 'nearest' });
}

function describeFailure(resultName) {
    const name = String(resultName || '');
    if (name.includes('TIMEOUT')) return 'Timed out';
    if (name.includes('EXECUTION_ERROR')) return 'Runtime error';
    return 'Wrong output';
}
