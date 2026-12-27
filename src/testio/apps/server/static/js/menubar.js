const toggle = document.getElementById('theme-toggle');

function setTheme(dark) {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    toggle.setAttribute('aria-pressed', String(dark));
}

const systemPreference = window.matchMedia('(prefers-color-scheme: dark)');
let preferred = systemPreference.matches;
let explicitTheme = false;
try {
    const saved = localStorage.getItem('testio-theme');
    if (saved) {
        preferred = saved === 'dark';
        explicitTheme = true;
    }
} catch { /* Storage is optional. */ }
setTheme(preferred);
systemPreference.addEventListener('change', event => {
    if (!explicitTheme) setTheme(event.matches);
});

function toggleTheme() {
    explicitTheme = true;
    setTheme(document.documentElement.dataset.theme !== 'dark');
    try {
        localStorage.setItem('testio-theme', document.documentElement.dataset.theme);
    } catch { /* The current page still reflects the selection. */ }
}

toggle.addEventListener('click', toggleTheme);
document.addEventListener('keydown', event => {
    if (event.ctrlKey && event.shiftKey && event.key === 'T') {
        event.preventDefault();
        toggleTheme();
    }
    if (event.altKey && !event.ctrlKey && !event.shiftKey) {
        const path = {1: '/student', 2: '/homework', 3: '/exam', 4: '/config-generator'}[event.key];
        if (path && document.querySelector(`.menu-bar nav a[href="${path}"]`)) {
            event.preventDefault();
            window.location.assign(path);
        }
    }
});
