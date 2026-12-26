// Older reports and one-point suites only need the existing test counts.
export function hasWeights(result) {
    return result.total_points > (result.total_tests ?? result.total);
}

export function pointsSummary(result) {
    if (!hasWeights(result)) return '';
    const total = Number(result.total_points);
    return ' · ' + Number(result.earned_points) + ' / ' + total + ' points';
}

export function testPoints(test, passed) {
    const weight = Number(test.weight ?? 1);
    return ' · ' + (passed ? weight : 0) + ' / ' + weight + (weight === 1 ? ' point' : ' points');
}
