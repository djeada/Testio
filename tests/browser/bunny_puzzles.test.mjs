// Run with node --test tests/browser/bunny_puzzles.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { LEVELS, choices, trace } from '../../src/testio/apps/server/static/js/bunny_puzzles.js';

test('the first four puzzles introduce one new arrow at a time', () => {
    assert.equal(LEVELS.length, 12);
    assert.deepEqual(LEVELS[0].solution, ['right']);
    assert.deepEqual(LEVELS[1].solution, ['right', 'right']);
    assert.deepEqual(choices(LEVELS[0]), ['right']);
    assert.deepEqual(choices(LEVELS[1]), ['left', 'right']);
    assert.deepEqual(choices(LEVELS[2]), ['left', 'right', 'down']);
    for (const level of LEVELS.slice(3)) {
        assert.deepEqual(choices(level), ['left', 'right', 'up', 'down']);
    }
});

// Exhaust all programs that fit the available slots, independently of the hint.
function* programs(palette, slots, prefix = []) {
    yield prefix;
    if (prefix.length === slots) return;
    for (const command of palette) yield* programs(palette, slots, [...prefix, command]);
}

for (const [index, level] of LEVELS.entries()) {
    test('puzzle ' + (index + 1) + ' has a playable board and a shortest hint', () => {
        const { rows, solution, repeat } = level;
        const width = rows[0].length;
        assert.ok(width >= 2 && width <= 6 && rows.length <= 4);
        assert.ok(rows.every(row => row.length === width && row.trim() && /^[S.C ]+$/.test(row)));
        for (let x = 0; x < width; x++) assert.ok(rows.some(row => row[x] !== ' '));
        const board = rows.join('');
        assert.equal(board.match(/S/g)?.length, 1);
        const carrots = board.match(/C/g)?.length || 0;
        assert.ok(carrots >= (index < 4 ? 1 : 2));
        if (index >= 4 && index < 8) assert.ok(board.includes(' '));

        assert.equal(Boolean(repeat), index >= 8);
        const palette = choices(level);
        assert.ok(solution.length >= 1 && solution.length <= 5);
        assert.ok(solution.every(command => palette.includes(command)));
        const result = trace(level, solution, repeat);
        assert.ok(result.won);
        assert.equal(result.steps.length, solution.length * (repeat ? 2 : 1));
        assert.equal(result.steps.filter(step => step.picked).length, carrots);
        assert.ok(result.steps.at(-1).picked);

        let solvable = false;
        for (const candidate of programs(palette, solution.length)) {
            if (repeat) assert.ok(!trace(level, candidate).won, 'a one-pass shortcut exists');
            if (trace(level, candidate, repeat).won) {
                assert.equal(candidate.length, solution.length, 'a shorter solution exists');
                solvable = true;
            }
        }
        assert.ok(solvable);
    });
}

test('repeating reuses command indices and continues from the first pass', () => {
    const level = LEVELS[8];
    assert.equal(trace(level, level.solution).won, false);
    assert.deepEqual(trace(level, level.solution, true), {
        steps: [
            { x: 1, y: 0, index: 0, pass: 0, picked: false, blocked: false },
            { x: 2, y: 0, index: 1, pass: 0, picked: true, blocked: false },
            { x: 3, y: 0, index: 0, pass: 1, picked: false, blocked: false },
            { x: 4, y: 0, index: 1, pass: 1, picked: true, blocked: false },
        ],
        won: true,
    });
});

test('a gap, edge or unknown command stops the run on the last grass square', () => {
    const level = LEVELS[4];
    for (const command of ['right', 'up', 'unknown']) {
        const result = trace(level, ['right', command, 'down', 'right'], true);
        assert.equal(result.won, false);
        assert.equal(result.steps.length, 2);
        assert.deepEqual(result.steps[1], {
            x: 1, y: 0, index: 1, pass: 0, picked: false, blocked: true,
        });
    }
});

test('a repeated program can hit the edge on its second pass', () => {
    const result = trace(LEVELS[2], ['right'], true);
    assert.equal(result.won, false);
    assert.deepEqual(result.steps.at(-1), {
        x: 1, y: 0, index: 0, pass: 1, picked: false, blocked: true,
    });
});

test('revisiting grass never collects a carrot twice and retries reset the board', () => {
    const level = LEVELS[7];
    const commands = ['right', 'up', 'down', 'up'];
    const first = trace(level, commands);
    assert.deepEqual(first.steps.map(step => step.picked), [true, true, false, false]);
    assert.equal(first.won, false);
    assert.deepEqual(trace(level, commands), first);
    assert.ok(trace(level, level.solution).won);
});

test('no commands leave the board unchanged and the last carrot ends both passes', () => {
    assert.deepEqual(trace(LEVELS[0], [], true), { steps: [], won: false });
    assert.deepEqual(trace(LEVELS[0], ['right', 'right'], true), {
        steps: [{ x: 1, y: 0, index: 0, pass: 0, picked: true, blocked: false }],
        won: true,
    });
});
