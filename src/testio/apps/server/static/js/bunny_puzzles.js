// S is the start, C is a carrot, . is grass and a space is a gap.
// Each solution also determines how many command slots the puzzle provides.
export const LEVELS = [
    // First hops and turns.
    { rows: ['SC'], solution: ['right'] },
    { rows: ['S.C'], solution: ['right', 'right'] },
    { rows: ['S.', '.C'], solution: ['right', 'down'] },
    { rows: ['C..', '..S'], solution: ['up', 'left', 'left'] },

    // Follow the grass, collect every carrot, then retrace a step at the fork.
    { rows: ['SC ', ' .C'], solution: ['right', 'down', 'right'] },
    { rows: ['C S', 'C..'], solution: ['down', 'left', 'left', 'up'] },
    { rows: ['  .C', ' C. ', 'S.  '], solution: ['right', 'up', 'right', 'up', 'right'] },
    { rows: [' C ', 'SC.', '  C'], solution: ['right', 'up', 'down', 'right', 'down'] },

    // Run the same short program twice, continuing from the first pass.
    { rows: ['S.C.C'], solution: ['right', 'right'], repeat: true },
    { rows: ['S. ', ' C.', '  C'], solution: ['right', 'down'], repeat: true },
    { rows: ['C.   ', ' .C. ', '   .S'], solution: ['left', 'up', 'left'], repeat: true },
    {
        rows: ['..C  ', 'S .C.', '  C .', '    C'],
        solution: ['up', 'right', 'right', 'down', 'down'],
        repeat: true,
    },
];

const moves = new Map([
    ['left', [-1, 0]],
    ['right', [1, 0]],
    ['up', [0, -1]],
    ['down', [0, 1]],
]);

export function choices(level) {
    if (level === LEVELS[0]) return ['right'];
    if (level === LEVELS[1]) return ['left', 'right'];
    if (level === LEVELS[2]) return ['left', 'right', 'down'];
    return [...moves.keys()];
}

// Keep all run state local so hints, retries and animation use the same rules.
export function trace(level, commands, repeat = false) {
    const grid = level.rows.map(row => [...row]);
    let y = level.rows.findIndex(row => row.includes('S'));
    let x = level.rows[y].indexOf('S');
    let remaining = grid.reduce((count, row) => count + row.filter(cell => cell === 'C').length, 0);
    const steps = [];

    for (let pass = 0; pass < (repeat ? 2 : 1); pass++) {
        for (const [index, command] of commands.entries()) {
            const move = moves.get(command);
            const cell = move && grid[y + move[1]]?.[x + move[0]];
            if (!cell || cell === ' ') {
                steps.push({ x, y, index, pass, picked: false, blocked: true });
                return { steps, won: false };
            }

            x += move[0];
            y += move[1];
            const picked = cell === 'C';
            if (picked) {
                grid[y][x] = '.';
                remaining--;
            }
            steps.push({ x, y, index, pass, picked, blocked: false });
            if (remaining === 0) return { steps, won: true };
        }
    }
    return { steps, won: false };
}
