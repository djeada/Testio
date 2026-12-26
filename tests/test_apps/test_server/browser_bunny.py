"""Opt-in Chromium tests for the visual programming activity at /play."""

import pytest
from playwright.sync_api import expect

from .browser_grading import browser as browser
from .browser_grading import site as site


@pytest.fixture
def game(site, browser):
    page = browser.new_page(
        base_url=site,
        viewport={"width": 390, "height": 844},
        has_touch=True,
        reduced_motion="reduce",
    )
    errors = []
    page.on("pageerror", lambda exc: errors.append(exc))
    page.set_default_timeout(7000)
    assert page.goto("/play").ok
    expect(page.locator("#game")).to_have_attribute("data-level", "0")
    yield page
    assert not errors


def test_touch_retry_and_resume(game):
    right = game.locator('button[data-move="right"]')
    run = game.locator("#run")
    advance = game.locator("#advance")
    undo = game.locator("#undo")
    pointer = game.locator("#pointer")

    assert game.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(advance).to_be_hidden()
    expect(pointer).to_be_in_viewport(ratio=1)
    expect(game.locator(".cue")).to_have_attribute("data-move", "right")
    right.tap()
    expect(game.locator(".cue")).to_have_id("run")
    run.tap()
    expect(pointer).to_be_hidden()
    advance.tap()
    expect(game.locator("#game")).to_have_attribute("data-level", "1")
    game.reload()
    expect(game.locator("#game")).to_have_attribute("data-level", "1")

    # A wrong second hop should leave the first hop available for a retry.
    right.tap()
    game.locator('button[data-move="left"]').tap()
    run.tap()
    expect(undo).to_be_enabled()
    expect(advance).to_be_hidden()
    undo.tap()
    expect(undo).to_be_enabled()
    game.locator("#hint").tap()
    right.tap()
    run.tap()
    expect(advance).to_be_visible()
    game.reload()  # A solved puzzle should stay solved even before tapping next.
    expect(game.locator("#game")).to_have_attribute("data-level", "2")


def test_storage_disabled_still_allows_play(game):
    game.add_init_script(
        "Object.defineProperty(window, 'localStorage', "
        "{get() { throw new Error('Storage disabled') }})"
    )
    game.reload()
    game.locator('button[data-move="right"]').tap()
    game.locator("#run").tap()
    game.locator("#advance").tap()
    expect(game.locator("#game")).to_have_attribute("data-level", "1")
    game.reload()
    expect(game.locator("#game")).to_have_attribute("data-level", "0")


def test_pictures_alone_guide_touch_players_through_the_trail(game):
    # Follow the hand without reading the puzzle data, labels or key bindings.
    for index in range(12):
        width, height = (568, 320) if index % 2 else (320, 568)
        game.set_viewport_size({"width": width, "height": height})
        if index not in (0, 1, 8):
            game.locator("#hint").tap()
        for _ in range(7):  # At most five arrows, repeat and play.
            expect(game.locator("#pointer")).to_be_visible()
            cue = game.locator(".cue")
            expect(cue).to_be_in_viewport(ratio=1)
            cue.tap()
            if game.locator("#advance").is_visible():
                break
        expect(game.locator("#progress .done")).to_have_count(index + 1)
        game.locator("#advance").tap()
    expect(game.locator("#stops button:enabled")).to_have_count(12)


def test_keyboard_solves_every_puzzle_and_revisits_the_map(game):
    # Read the published puzzles, then exercise the actual controls and win state.
    levels = game.evaluate(
        "async () => (await import('/static/js/bunny_puzzles.js')).LEVELS"
    )
    assert len(levels) == 12
    repeat = game.locator("#repeat")
    advance = game.locator("#advance")
    trail = game.locator("#trail-map")

    game.keyboard.press("ArrowRight")
    expect(game.locator("#undo")).to_be_enabled()
    game.keyboard.press("Backspace")
    expect(game.locator("#undo")).to_be_disabled()
    for index, level in enumerate(levels):
        expect(game.locator("#game")).to_have_attribute("data-level", str(index))
        expect(advance).to_be_hidden()
        for move in level["solution"]:
            game.keyboard.press("Arrow" + move.capitalize())
        if index >= 8:
            assert level["repeat"]
            expect(repeat).to_be_visible()
            expect(repeat).to_have_attribute("aria-pressed", "false")
            if index == 8:
                expect(game.locator(".cue")).to_have_id("repeat")
            game.keyboard.press("r")
            expect(repeat).to_have_attribute("aria-pressed", "true")
            expect(game.locator("#echo svg")).to_have_count(len(level["solution"]))
        else:
            expect(repeat).to_be_hidden()
        game.keyboard.press("Enter")
        expect(advance).to_be_visible()
        advance.click()

    expect(trail).to_be_visible()
    trail.locator('button[data-level-index="0"]').click()
    expect(trail).to_be_hidden()
    expect(game.locator("#game")).to_have_attribute("data-level", "0")
    game.locator("#map-toggle").click()
    trail.locator('button[data-level-index="11"]').click()
    expect(trail).to_be_hidden()
    expect(game.locator("#game")).to_have_attribute("data-level", "11")
