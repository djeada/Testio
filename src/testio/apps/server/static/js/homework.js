import { hasWeights, pointsSummary, testPoints } from './points.js';

const byId = id => document.getElementById(id);
const config = byId('config-file');
const programs = byId('student-files');
const files = byId('file-list');
const submit = byId('run-homework-btn');
const status = byId('upload-status');
const summary = byId('results-summary');
const message = byId('results-message');
const results = byId('student-results');
const reviewOnly = byId('review-only');
const exportCsv = byId('export-csv-btn');
const printReport = byId('export-pdf-btn');

const selected = [];
let grades = [];

function clearResults(text) {
    grades = [];
    byId('report-suite').textContent = '';
    results.replaceChildren();
    reviewOnly.checked = false;
    summary.hidden = true;
    message.hidden = false;
    message.textContent = text;
    exportCsv.disabled = printReport.disabled = true;
}

function updateSelection() {
    const suite = config.files[0];
    byId('config-filename').textContent = suite ? suite.name : 'Choose a JSON file';
    byId('students-filename').textContent = selected.length ? 'Add more programs' : 'Choose program files';
    byId('clear-files').hidden = !selected.length;
    submit.disabled = !suite || !selected.length;
    status.classList.remove('error');
    status.textContent = selected.length
        ? selected.length + (selected.length === 1 ? ' program selected.' : ' programs selected.') +
            (suite ? '' : ' Choose a test suite.')
        : 'Choose at least one program.';
    clearResults('Scores and test details will appear here after grading.');
    files.replaceChildren();
    selected.forEach((file, index) => {
        const row = document.createElement('li');
        const name = document.createElement('span');
        name.textContent = file.name;
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.textContent = 'Remove';
        remove.setAttribute('aria-label', 'Remove ' + file.name);
        remove.addEventListener('click', () => {
            selected.splice(index, 1);
            updateSelection();
            const next = files.children[index] || files.lastElementChild;
            (next ? next.querySelector('button') : programs).focus();
        });
        row.append(name, remove);
        files.append(row);
    });
}

config.addEventListener('change', updateSelection);
programs.addEventListener('change', () => {
    selected.push(...programs.files);
    // Keep the list across multiple selections, including files with the same name.
    programs.value = '';
    updateSelection();
});
byId('clear-files').addEventListener('click', () => {
    selected.length = 0;
    updateSelection();
    programs.focus();
});

byId('grading-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.matches(':disabled')) return;
    const body = new FormData();
    body.append('config_file', config.files[0]);
    selected.forEach(file => body.append('student_files', file));

    byId('uploads').disabled = true;
    status.classList.remove('error');
    status.textContent = 'Grading submissions…';
    clearResults('Waiting for results from the server.');
    try {
        const response = await teacherFetch('/homework_submission', { method: 'POST', body });
        if (!response.ok) {
            throw new Error(await responseErrorMessage(response, 'Grading failed (HTTP ' + response.status + ').'));
        }
        const {student_results: students} = await response.json();
        if (!students?.length || students.some(student => !student.total_tests)) {
            throw new Error('No tests were graded. Check that the suite contains test cases.');
        }
        if (students.length !== selected.length) {
            throw new Error('The server returned an incomplete set of grades. Try again.');
        }
        displayResults(students);
        status.textContent = 'Grading complete.';
    } catch (error) {
        clearResults('No grades available for this run.');
        status.classList.add('error');
        status.textContent = error.message || 'Check the files and try again.';
    } finally {
        byId('uploads').disabled = false;
    }
});

const passedAll = student => student.passed_tests === student.total_tests;

function displayResults(students) {
    grades = students;
    message.hidden = true;
    summary.hidden = false;
    byId('report-suite').textContent = config.files[0].name;
    byId('total-students').textContent = students.length;
    const total = students.reduce((sum, student) => sum + student.score, 0);
    byId('avg-score').textContent = (total / students.length).toFixed(2) + '%';
    byId('all-passed').textContent = students.filter(passedAll).length;
    students.forEach(student => results.append(studentRow(student)));
    filterResults();
}

function visibleGrades() {
    return grades.filter(student => !reviewOnly.checked || !passedAll(student));
}

function filterResults() {
    grades.forEach((student, i) => {
        results.children[i].hidden = reviewOnly.checked && passedAll(student);
    });
    const count = visibleGrades().length;
    byId('result-count').textContent = count
        ? 'Showing ' + count + ' of ' + grades.length + '. Exports include visible rows.'
        : 'Every submission passed all tests.';
    exportCsv.disabled = printReport.disabled = !count;
}

reviewOnly.addEventListener('change', filterResults);

function escapeHtml(value) {
    const span = document.createElement('span');
    span.textContent = value ?? '';
    return span.innerHTML;
}

function studentRow(student) {
    const row = document.createElement('details');
    row.innerHTML = `<summary>
        <strong><bdi>${escapeHtml(student.student_name)}</bdi></strong>
        <span class="muted">${escapeHtml(student.passed_tests)} / ${escapeHtml(student.total_tests)} passed${pointsSummary(student)}</span>
        <strong class="${passedAll(student) ? 'passed' : 'review'}">${escapeHtml(student.score)}%</strong>
    </summary>`;

    // Avoid rendering potentially large program outputs until a row is expanded.
    row.addEventListener('toggle', () => {
        const weighted = hasWeights(student);
        const details = student.test_results.map((test, i) => testDetails(test, i, weighted));
        row.insertAdjacentHTML('beforeend', details.join(''));
    }, { once: true });
    return row;
}

const statuses = new Map([
    ['MATCH', 'Passed'],
    ['MISMATCH', 'Output mismatch'],
    ['TIMEOUT', 'Timed out'],
    ['EXECUTION_ERROR', 'Execution error'],
]);

function testDetails(test, index, weighted) {
    const result = test.result_name || String(test.result).split('.').pop();
    const fields = [['Input', test.input], ['Expected', test.expected_output], ['Actual', test.output]];
    if (test.error) fields.push(['Standard error', test.error]);
    const values = fields.map(([label, text]) => `<div>
        <dt>${label}</dt>
        <dd>${text ? '<pre tabindex="0"><code>' + escapeHtml(text) + '</code></pre>' : '<em>Empty</em>'}</dd>
    </div>`);
    return `<article class="test-case">
        <h3>Test ${index + 1} <span class="${result === 'MATCH' ? 'passed' : 'review'}">
            ${statuses.get(result) || 'Unknown result'}${weighted ? testPoints(test, result === 'MATCH') : ''}
        </span></h3>
        <dl>${values.join('')}</dl>
    </article>`;
}

function csvCell(value) {
    // Filenames may start with spreadsheet formula markers, even after whitespace.
    const text = String(value).replace(/^\s*[=+\-@\t\r\n]/, "'$&");
    return '"' + text.replaceAll('"', '""') + '"';
}

exportCsv.addEventListener('click', () => {
    const rows = [['Program', 'Passed tests', 'Failed tests', 'Total tests', 'Score (%)']];
    const weighted = grades.some(hasWeights);
    if (weighted) rows[0].push('Earned points', 'Total points');
    for (const student of visibleGrades()) {
        const row = [student.student_name, student.passed_tests, student.failed_tests,
            student.total_tests, student.score];
        if (weighted) row.push(student.earned_points, student.total_points);
        rows.push(row);
    }
    const csv = rows.map(row => row.map(csvCell).join(',')).join('\r\n');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    link.download = 'homework-grades.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

printReport.addEventListener('click', () => window.print());
