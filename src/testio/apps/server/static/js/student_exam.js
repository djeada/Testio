// Student Exam Page JavaScript
import { pointsSummary } from './points.js';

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
const retryStatus = document.getElementById('retry-status-btn');
const draftHint = document.getElementById('draft-hint');
let submitted = false;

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

// Source belongs only to this exam tab. Never put it in persistent storage.
const draftKey = TOKEN_STORAGE_KEY + '-draft';
let joined = loadJoin();

function saveDraft() {
    try {
        if (submitted || !codeEditor.value) {
            sessionStorage.removeItem(draftKey);
            draftHint.textContent = 'Keep this tab open until you submit.';
        } else {
            sessionStorage.setItem(draftKey, JSON.stringify({
                studentId: studentIdInput.value.trim(),
                code: codeEditor.value,
            }));
            draftHint.textContent = 'Draft saved in this tab. Closing it clears your draft.';
        }
    } catch {
        draftHint.textContent = 'Draft could not be saved. Copy your code before leaving this page.';
    }
}

function restoreDraft() {
    try {
        const draft = JSON.parse(sessionStorage.getItem(draftKey));
        if (!draft || typeof draft.code !== 'string' || typeof draft.studentId !== 'string') return;
        if (joined && joined.studentId !== draft.studentId) return;
        studentIdInput.value = draft.studentId;
        codeEditor.value = draft.code;
        draftHint.textContent = 'Draft restored from this tab. Closing it clears your draft.';
    } catch {
        // Storage is optional. The editor and submission flow still work.
    }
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
studentIdInput.addEventListener('input', saveDraft);
codeEditor.addEventListener('input', () => {
    saveDraft();
    if (!retryStatus.hidden) return;
    resultsSection.hidden = true;
    progress.textContent = 'You can submit a final answer only once.';
    error.textContent = '';
});

function setBusy(busy) {
    testCodeBtn.disabled = submitCodeBtn.disabled = busy || submitted;
    studentIdInput.readOnly = codeEditor.readOnly = busy || submitted;
    retryStatus.hidden = true;
}

function showFinal(result, restored) {
    submitted = true;
    saveDraft();
    if (restored) {
        // A different tab may have submitted a different version.
        document.getElementById('draft').hidden = true;
        codeEditor.value = '';
    } else {
        draftHint.textContent = 'Your final answer is saved.';
    }
    submitCodeBtn.textContent = 'Submitted';
    testCodeBtn.hidden = true;
    error.textContent = '';
    progress.textContent = 'Final answer submitted. ' + result.passed_tests
        + ' of ' + result.total_tests + ' tests passed.';
    displayTestResults(result);
}

// The server is authoritative after a reload or a lost response. Never
// replay a final submission automatically.
async function checkSubmission() {
    setBusy(true);
    progress.textContent = 'Checking submission…';
    error.textContent = '';
    try {
        const response = await fetch('/api/exam/submission_status', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                session_id: SESSION_ID,
                student_id: joined.studentId,
                student_token: joined.token,
            }),
        });
        if (response.status === 403) {
            // The teacher may have released the ID while this tab was open.
            try {
                if (loadJoin()?.token === joined.token) localStorage.removeItem(TOKEN_STORAGE_KEY);
            } catch { /* The in-memory join is still cleared. */ }
            joined = null;
            studentIdInput.disabled = false;
            progress.textContent = 'Your exam ID was reset. Check it before testing or submitting again.';
        } else {
            if (!response.ok) throw new Error(await errorMessage(response, 'Could not check submission.'));
            const result = await response.json();
            if (result.submitted) showFinal(result, true);
            else progress.textContent = 'No final answer recorded. You can submit once.';
        }
        setBusy(false);
    } catch {
        progress.textContent = '';
        error.textContent = 'Could not confirm your submission. Check again when you’re connected.';
        retryStatus.hidden = false;
        // Leave the draft available for copying while the status is unknown.
        codeEditor.readOnly = false;
    }
}

retryStatus.addEventListener('click', checkSubmission);

async function runCode(final) {
    const studentId = studentIdInput.value.trim();
    const endpoint = final ? '/api/exam/submit_code' : '/api/exam/test_code';
    setBusy(true);
    resultsSection.hidden = true;
    progress.textContent = final ? 'Submitting…' : 'Running tests…';
    let sendingFinal = false;
    try {
        const token = await ensureJoined(studentId);
        sendingFinal = final;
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
            const message = await errorMessage(response, 'Could not grade your code.');
            if (final && ([403, 409].includes(response.status) || response.status >= 500)) {
                await checkSubmission();
                if (submitted || !joined || !retryStatus.hidden) return;
            }
            sendingFinal = false;
            throw new Error(message);
        }
        const result = await response.json();
        if (final) {
            showFinal(result, false);
        } else {
            progress.textContent = 'Test run complete. ' + result.passed_tests
                + ' of ' + result.total_tests + ' tests passed.';
            displayTestResults(result);
        }
    } catch (reason) {
        if (sendingFinal) {
            await checkSubmission();
            return;
        }
        progress.textContent = '';
        error.textContent = reason.message;
    } finally {
        if (retryStatus.hidden) setBusy(false);
    }
}

restoreDraft();
if (joined) {
    studentIdInput.value = joined.studentId;
    studentIdInput.disabled = true;
    checkSubmission();
}

function displayTestResults(result) {
    const score = document.createElement('div');
    score.className = 'score-display';
    const value = document.createElement('span');
    value.className = 'score-value';
    value.textContent = result.score + '%';
    score.append(value, result.passed_tests + ' / ' + result.total_tests + ' tests passed' + pointsSummary(result));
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
