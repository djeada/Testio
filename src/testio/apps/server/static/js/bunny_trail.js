import { LEVELS, choices, trace } from './bunny_puzzles.js';

const byId = id => document.getElementById(id);
const game = byId('game');
const board = byId('board');
const palette = [...document.querySelectorAll('[data-move]')];
const run = byId('run');
const undo = byId('undo');
const repeat = byId('repeat');
const advance = byId('advance');
const trailMap = byId('trail-map');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const storageKey = 'testio.bunny-trail.v1';
const last = LEVELS.length - 1;

let completed = 0;
let index = 0;
let level;
let start;
let bunny;
let program = [];
let twice = false;
let phase = 'editing';
let guide = false;

function loadProgress() {
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey));
        if (Number.isInteger(saved?.completed) && saved.completed >= 0 && saved.completed <= LEVELS.length) {
            completed = saved.completed;
            const max = Math.min(completed, last);
            index = Number.isInteger(saved.current) && saved.current >= 0 && saved.current <= max
                ? saved.current : max;
        }
    } catch { /* A fresh trail also works when storage is disabled. */ }
}

function saveProgress() {
    const current = phase === 'won' ? Math.min(index + 1, last) : index;
    try {
        localStorage.setItem(storageKey, JSON.stringify({ completed, current }));
    } catch { /* Keep playing in memory. */ }
}

function icon(name, direction = '') {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', ('icon ' + direction).trim());
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('viewBox', '0 0 48 48');
    const use = document.createElementNS(svg.namespaceURI, 'use');
    use.setAttribute('href', '#i-' + name);
    svg.append(use);
    return svg;
}

function picture(name) {
    const image = new Image();
    image.src = '/static/img/' + name + '.svg';
    image.alt = '';
    image.draggable = false;
    return image;
}

function showProgress() {
    const dots = LEVELS.map((_, n) => {
        const dot = document.createElement('i');
        if (n === index) dot.className = 'current';
        if (n < completed) {
            dot.classList.add('done');
            dot.append(icon('star'));
        } else if (n === index) {
            dot.append(picture('carrot'));
        }
        return dot;
    });
    byId('progress').replaceChildren(...dots);
    byId('map-toggle').setAttribute('aria-label',
        'Open trail map. Puzzle ' + (index + 1) + '. ' + completed + ' of ' + LEVELS.length + ' completed.');
}

function position(node, x, y) {
    node.style.setProperty('--x', x);
    node.style.setProperty('--y', y);
}

function buildBoard() {
    board.replaceChildren();
    board.style.setProperty('--cols', level.rows[0].length);
    board.style.setProperty('--rows', level.rows.length);
    const description = [];
    level.rows.forEach((row, y) => {
        [...row].forEach((item, x) => {
            if (item === ' ') return;
            const square = document.createElement('div');
            square.className = 'square';
            square.id = 'cell-' + x + '-' + y;
            position(square, x, y);
            if (item === 'S') start = { x, y };
            if (item === 'C') {
                const goal = document.createElement('div');
                goal.className = 'goal';
                goal.append(picture('carrot'));
                square.append(goal);
            }
            board.append(square);
        });
        const names = { S: 'bunny', C: 'carrot', '.': 'path', ' ': 'gap' };
        description.push('Row ' + (y + 1) + ': ' + [...row].map(c => names[c]).join(', '));
    });
    board.setAttribute('aria-label', description.join('. '));
    bunny = document.createElement('div');
    bunny.id = 'bunny';
    const face = document.createElement('div');
    face.className = 'face';
    face.append(picture('bunny'));
    bunny.append(face);
    board.append(bunny);
    rewind();
}

function rewind() {
    board.classList.add('reset');
    board.querySelectorAll('.picked').forEach(el => el.classList.remove('picked'));
    board.querySelectorAll('.visited').forEach(el => el.classList.remove('visited'));
    bunny.className = level.solution[0] === 'left' ? 'facing-left' : '';
    position(bunny, start.x, start.y);
    // Finish the reset before animating a new run, even on an immediate retry.
    void board.offsetWidth;
    board.classList.remove('reset');
}

function openPuzzle(n) {
    index = n;
    level = LEVELS[index];
    game.dataset.level = index;
    game.dataset.chapter = Math.floor(index / 4);
    phase = 'editing';
    program = [];
    twice = false;
    guide = index < 2 || index === 8;
    advance.disabled = true;
    byId('controls').hidden = false;
    byId('success').hidden = true;
    byId('celebrate').replaceChildren();
    byId('message').textContent = 'Puzzle ' + (index + 1) + '. ' + level.solution.length + ' spaces.';
    const allowed = choices(level);
    palette.forEach(btn => { btn.hidden = !allowed.includes(btn.dataset.move); });
    repeat.hidden = !level.repeat;
    buildBoard();
    showProgress();
    drawProgram();
}

function drawProgram() {
    const slots = [];
    const copy = [];
    const busy = phase === 'playing';
    for (let n = 0; n < level.solution.length; n++) {
        const slot = document.createElement('li');
        const move = program[n];
        if (move) {
            const button = document.createElement('button');
            button.className = 'tile ' + move;
            button.append(icon('arrow'));
            button.setAttribute('aria-label', 'Remove hop ' + (n + 1) + ', ' + move);
            button.disabled = busy;
            button.addEventListener('click', () => removeHop(n));
            slot.append(button);
            copy.push(icon('arrow', move));
        } else {
            slot.className = 'empty';
            slot.setAttribute('aria-label', 'Empty slot ' + (n + 1));
        }
        slots.push(slot);
    }
    byId('slots').replaceChildren(...slots);
    byId('echo').replaceChildren(...copy);
    byId('echo').hidden = !twice;
    repeat.classList.remove('active');
    repeat.setAttribute('aria-pressed', String(twice));
    repeat.disabled = busy;
    palette.forEach(btn => { btn.disabled = busy || program.length >= slots.length; });
    run.disabled = undo.disabled = busy || !program.length;
    byId('hint').disabled = byId('map-toggle').disabled = busy;
    showCue();
}

function moveButton(direction) {
    return palette.find(btn => btn.dataset.move === direction);
}

// A valid alternative path should never be flagged simply because it differs
// from the example. Search the small remaining space for a matching completion.
function nextAction() {
    const allowed = choices(level);
    function complete(prefix) {
        const { steps, won } = trace(level, prefix, !!level.repeat);
        if (won) return prefix;
        if (steps.some(step => step.blocked && step.pass === 0) || prefix.length === level.solution.length) return null;
        for (const move of allowed) {
            const result = complete([...prefix, move]);
            if (result) return result;
        }
        return null;
    }
    const route = program.every((move, n) => move === level.solution[n]) ? level.solution : complete(program);
    if (!route) return undo;
    if (route.length > program.length) return moveButton(route[program.length]);
    if (level.repeat && !twice) return repeat;
    return run;
}

function showCue() {
    const pointer = byId('pointer');
    document.querySelector('.cue')?.classList.remove('cue');
    pointer.setAttribute('hidden', '');
    if (!guide || phase === 'playing' || phase === 'won' || trailMap.open) return;
    const target = nextAction();
    target.classList.add('cue');
    const bounds = target.getBoundingClientRect();
    pointer.removeAttribute('hidden');
    // Keep the tilted hand on screen even on the bottom row in landscape.
    pointer.style.left = Math.min(innerWidth - pointer.clientWidth * 1.4, bounds.left + bounds.width * .48) + 'px';
    pointer.style.top = Math.min(innerHeight - pointer.clientHeight * 1.16, bounds.top + bounds.height * .59) + 'px';
    byId('message').textContent = 'Hint: ' + target.getAttribute('aria-label');
}

function edit() {
    if (phase === 'retry') rewind();
    phase = 'editing';
    byId('message').textContent = program.length ? program.join(', ') : 'Program cleared.';
    drawProgram();
}

function addHop(move) {
    if (moveButton(move).disabled || moveButton(move).hidden) return;
    program.push(move);
    edit();
}

function removeHop(n) {
    if (undo.disabled) return;
    program.splice(n, 1);
    edit();
}

function toggleRepeat() {
    if (repeat.hidden || repeat.disabled) return;
    twice = !twice;
    edit();
}

function pause(ms) {
    return reducedMotion.matches ? Promise.resolve() : new Promise(resolve => setTimeout(resolve, ms));
}

async function play() {
    if (run.disabled || phase === 'won') return;
    phase = 'playing';
    rewind();
    drawProgram();
    const { steps, won } = trace(level, program, twice);
    for (const step of steps) {
        const slot = byId('slots').children[step.index];
        slot.classList.add('current');
        const copy = step.pass === 1 ? byId('echo').children[step.index] : null;
        copy?.classList.add('current');
        if (step.pass === 1 && step.index === 0) {
            repeat.classList.add('active');
            await pause(470);
        }
        const move = program[step.index];
        if (move === 'left' || move === 'right') bunny.classList.toggle('facing-left', move === 'left');
        byId('message').textContent = 'Hop ' + (step.index + 1) + ': ' + move;
        bunny.classList.add(step.blocked ? 'bump' : 'hop');
        position(bunny, step.x, step.y);
        await pause(325);
        const square = byId('cell-' + step.x + '-' + step.y);
        if (step.picked) square.querySelector('.goal').classList.add('picked');
        if (!step.blocked) square.classList.add('visited');
        await pause(160);
        bunny.classList.remove('hop', 'bump');
        slot.classList.remove('current');
        copy?.classList.remove('current');
        await pause(100);
    }
    if (won) {
        finish();
    } else {
        phase = 'retry';
        guide = true;
        drawProgram();
        const blocked = steps.find(step => step.blocked);
        if (blocked) byId('slots').children[blocked.index].classList.add('mistake');
    }
}

function finish() {
    phase = 'won';
    completed = Math.max(completed, index + 1);
    saveProgress();
    showProgress();
    bunny.classList.add('happy');
    byId('controls').hidden = true;
    byId('success').hidden = false;
    advance.disabled = false;
    byId('map-toggle').disabled = false;
    byId('hint').disabled = true;
    advance.setAttribute('aria-label', index === last ? 'View completed trail' : 'Next puzzle');
    advance.replaceChildren(icon(index === last ? 'star' : 'next'));
    byId('message').textContent = 'All carrots collected. ' + advance.getAttribute('aria-label') + '.';
    if (reducedMotion.matches) return;
    const colors = ['#ff7961', '#fff397', '#fff', '#78e1ed', '#ae8bee'];
    for (let n = 0; n < 36; n++) {
        const spark = document.createElement('i');
        const angle = n * Math.PI / 18;
        spark.style.setProperty('--color', colors[n % colors.length]);
        spark.style.setProperty('--dx', Math.cos(angle) * (26 + n % 6 * 5) + 'vmin');
        spark.style.setProperty('--dy', Math.sin(angle) * (22 + n % 5 * 5) + 'vmin');
        spark.style.animationDelay = (n % 4) * .06 + 's';
        byId('celebrate').append(spark);
    }
}

function openMap() {
    const stops = byId('stops');
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    line.setAttribute('viewBox', '0 0 400 298');
    line.setAttribute('aria-hidden', 'true');
    const route = document.createElementNS(line.namespaceURI, 'path');
    route.setAttribute('d', 'M50 54Q100 19 150 40T250 48T350 54C410 95 372 146 350 148Q300 175 250 154T150 146T50 148C-10 194 24 247 50 249Q100 219 150 243T250 256T350 243');
    route.setAttribute('fill', 'none');
    route.setAttribute('stroke', '#fff6db');
    route.setAttribute('stroke-width', '9');
    route.setAttribute('stroke-dasharray', '12 6');
    line.append(route);
    stops.replaceChildren(line);
    const heights = [54, 40, 48, 54, 148, 154, 146, 148, 249, 243, 256, 243];
    LEVELS.forEach((_, n) => {
        const stop = document.createElement('button');
        const x = n >= 4 && n < 8 ? 3 - n % 4 : n % 4;
        stop.style.left = (x + .5) * 25 + '%';
        stop.style.top = heights[n] / 298 * 100 + '%';
        stop.dataset.levelIndex = n;
        stop.disabled = n > completed;
        const state = stop.disabled ? 'locked' : n < completed ? 'completed' : 'available';
        stop.setAttribute('aria-label', 'Puzzle ' + (n + 1) + ', ' + state);
        if (n === index) stop.setAttribute('aria-current', 'step');
        stop.append(n < completed ? icon('star') : stop.disabled ? icon('lock') : picture('bunny'));
        stop.addEventListener('click', () => {
            trailMap.close();
            openPuzzle(n);
            saveProgress();
        });
        stops.append(stop);
    });
    trailMap.showModal();
    showCue();
}

function nextPuzzle() {
    if (phase !== 'won') return;
    if (index === last) openMap();
    else {
        openPuzzle(index + 1);
        saveProgress();
    }
}

palette.forEach(btn => btn.addEventListener('click', () => addHop(btn.dataset.move)));
undo.addEventListener('click', () => removeHop(program.length - 1));
repeat.addEventListener('click', toggleRepeat);
run.addEventListener('click', play);
advance.addEventListener('click', nextPuzzle);
byId('replay').addEventListener('click', () => openPuzzle(index));
byId('map-toggle').addEventListener('click', openMap);
byId('close-map').addEventListener('click', () => trailMap.close());
trailMap.addEventListener('close', showCue);
byId('hint').addEventListener('click', () => { guide = true; showCue(); });
window.addEventListener('resize', showCue);
document.addEventListener('keydown', event => {
    if (trailMap.open || event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
    if (phase === 'playing') return;
    // Keep native keyboard activation for focused controls.
    if (event.key === 'Enter' && event.target.matches('button:enabled, a') && event.target.offsetWidth) return;
    if (phase === 'won') {
        if (event.key === 'Enter') nextPuzzle();
        return;
    }
    if (event.key.startsWith('Arrow')) addHop(event.key.slice(5).toLowerCase());
    else if (event.key === 'Backspace') removeHop(program.length - 1);
    else if (event.key.toLowerCase() === 'r') toggleRepeat();
    else if (event.key === 'Enter') play();
    else return;
    event.preventDefault();
});

loadProgress();
openPuzzle(index);
