const { app, BrowserWindow, dialog, screen } = require('electron');
const { execFile, spawn } = require('child_process');
const path = require('path');
const attachDownloads = require('./desktop-downloads');
const attachUnsavedProtection = require('./desktop-unsaved');

function createWindow () {
  // Work-area dimensions are already in logical pixels, including Windows display scaling.
  const area = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  const width = Math.min(1400, area.width), height = Math.min(900, area.height);
  const mainWindow = new BrowserWindow({
    width,
    height,
    x: area.x + Math.floor((area.width - width) / 2),
    y: area.y + Math.floor((area.height - height) / 2),
    minWidth: Math.min(1024, width),
    minHeight: Math.min(650, height),
    autoHideMenuBar: true,
    titleBarStyle: 'hidden',
    titleBarOverlay: {
      color: '#050505',
      symbolColor: '#ffffff',
      height: 35
    },
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true
    }
  });

  // Load the main index.html
  attachDownloads(mainWindow);
  attachUnsavedProtection(mainWindow);
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  
  // Optionally open dev tools
  // mainWindow.webContents.openDevTools();
}

if (app.isPackaged && process.argv[1] === '--smartedit-cartoon') {
  require('./scripts/cartoon.cjs');
} else if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
const run = require('util').promisify(execFile);
const fs = require('fs/promises');
function updates() {
  const { autoUpdater } = require('electron-updater');
  autoUpdater.allowPrerelease = true;
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.on('error', e => console.warn('Update check failed', e.message));
  const check = () => autoUpdater.checkForUpdates().catch(e => console.warn(e.message));
  check();
  setInterval(check, 6 * 3600000).unref();
}
app.whenReady().then(async () => {
  let root = __dirname, splash;
  const env = {...process.env};
  const verify = app.isPackaged && process.argv.includes('--verify-install');

  // Direct Electron/npm launches must perform the same backend check as the launcher.
  try {
    if (app.isPackaged) {
      root = verify ? await fs.mkdtemp(path.join(app.getPath('temp'), 'SmartEdit Test ')) :
        path.join(process.env.LOCALAPPDATA, 'SmartEdit AI', 'studio');
      await fs.mkdir(root, {recursive:true});
      Object.assign(env, {SMARTEDIT_ELECTRON:process.execPath, SMARTEDIT_VERSION:app.getVersion(),
        PYTHONNOUSERSITE:'1', PYTHONUTF8:'1', PYTHONPATH:'', PYTHONHOME:''});
      splash = new BrowserWindow({width:510,height:190,frame:false,show:!verify,backgroundColor:'#101827'});
      await splash.loadURL('data:text/html;charset=utf-8,'+encodeURIComponent('<body style="font:16px Segoe UI;background:#101827;color:white;padding:20px"><h2>Starting SmartEdit AI</h2>Preparing video tools. First launch may download FFmpeg (114 MiB). Please keep your internet connected.</body>'));
      const marker = path.join(root,'.installed');
      if ((await fs.readFile(marker,'utf8').catch(()=>'')) !== app.getVersion()) {
        await run(path.join(process.env.SystemRoot,'System32','tar.exe'), ['-xf',path.join(process.resourcesPath,'runtime.zip'),'-C',root],{windowsHide:true});
      }
    }
    await new Promise((resolve, reject) => {
      const launcher = spawn('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        path.join(root, 'scripts', 'desktop.ps1'), '-Action', verify ? 'Check' : 'Backend'],
      { cwd: root, env, windowsHide: true, timeout: 900000, stdio: ['ignore','pipe','pipe'] });
      let output = '';
      const capture = data => { output = (output + data).slice(-8192); };
      launcher.stdout.on('data', capture);
      launcher.stderr.on('data', capture);
      launcher.once('error', reject);
      // Windows may keep inherited pipes open for the lifetime of uvicorn.
      // PowerShell exits only after verifying backend ownership and health.
      launcher.once('exit', code => {
        launcher.stdout.destroy();
        launcher.stderr.destroy();
        if (code === 0) resolve();
        else reject(new Error(output.trim() || 'Backend startup failed or timed out.'));
      });
    });
    if (app.isPackaged) await fs.writeFile(path.join(root,'.installed'),app.getVersion());
    if (verify) return app.exit(0);
  } catch (error) {
    if (verify) { await fs.writeFile(path.join(root,'error.log'),error.message); return app.exit(1); }
    dialog.showErrorBox('SmartEdit could not start the video backend', error.message);
    app.quit();
    return;
  }
  createWindow();
  if (splash) splash.destroy();
  if (app.isPackaged) updates();

  app.on('activate', function () {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', function () {
  if (process.platform !== 'darwin') app.quit();
});
}
