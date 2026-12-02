// Viralens for Windows — a small window around the live Viralens app.
const { app, BrowserWindow, shell, Menu } = require('electron');
const path = require('path');

const HOME = 'https://alokkr1995.github.io/viralens/?source=windows';
const APP_HOST = 'alokkr1995.github.io';
const APP_PATH = '/viralens';

if (!app.requestSingleInstanceLock()) { app.quit(); }
app.setAppUserModelId('com.alok.viralens');

let win;
function inApp(url) {
  try { const u = new URL(url); return u.host === APP_HOST && u.pathname.startsWith(APP_PATH); } catch (e) { return false; }
}
function create() {
  win = new BrowserWindow({
    width: 1320, height: 880, minWidth: 380, minHeight: 600,
    backgroundColor: '#050505', title: 'Viralens', autoHideMenuBar: true, show: false,
    icon: path.join(__dirname, 'build', 'icon.png'),
    webPreferences: { contextIsolation: true, sandbox: true, spellcheck: false }
  });
  Menu.setApplicationMenu(null);
  win.webContents.setUserAgent(win.webContents.getUserAgent() + ' ViralensWindows/4.1');
  win.once('ready-to-show', () => win.show());
  // reels, YouTube, Instagram, Gmail, GitHub: open in the normal browser
  win.webContents.setWindowOpenHandler(({ url }) => { if (!inApp(url)) shell.openExternal(url); return { action: inApp(url) ? 'allow' : 'deny' }; });
  win.webContents.on('will-navigate', (e, url) => { if (!inApp(url)) { e.preventDefault(); shell.openExternal(url); } });
  win.webContents.on('before-input-event', (e, input) => {
    if (input.type === 'keyDown' && (input.key === 'F5' || (input.control && input.key.toLowerCase() === 'r'))) { win.webContents.reloadIgnoringCache(); e.preventDefault(); }
    if (input.type === 'keyDown' && input.alt && input.key === 'ArrowLeft' && win.webContents.canGoBack()) win.webContents.goBack();
  });
  win.loadURL(HOME);
}
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.whenReady().then(create);
app.on('window-all-closed', () => app.quit());
