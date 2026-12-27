const {app,BrowserWindow}=require('electron');
const fs=require('node:fs'), path=require('node:path');
const dir=path.resolve(process.argv[2]);
app.setPath('userData',path.join(dir,'profile'));
app.commandLine.appendSwitch('disable-background-timer-throttling');
app.commandLine.appendSwitch('disable-renderer-backgrounding');
if(process.env.SMARTEDIT_SOFTWARE_GL) app.commandLine.appendSwitch('use-angle','swiftshader');
const fail=e=>{fs.writeFileSync(path.join(dir,'error.txt'),String(e.stack||e));app.exit(1)};
app.whenReady().then(async()=>{
  const spec=JSON.parse(fs.readFileSync(path.join(dir,'scene.json'),'utf8'));
  const win=new BrowserWindow({show:false,webPreferences:{sandbox:true,contextIsolation:true,backgroundThrottling:false}});
  win.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  await win.loadFile(path.join(__dirname,'cartoon.html'));
  const js=src=>win.webContents.executeJavaScript(src);
  await js('start('+JSON.stringify(spec)+')');
  const file=fs.openSync(path.join(dir,'frames.mjpg'),'w');
  for(let i=0;i<spec.count;i++){
    if(!fs.existsSync(path.join(dir,'scene.json')))break;
    const frame=await js('drawFrame('+i+')');
    fs.writeSync(file,Buffer.from(frame,'base64'));
    if(i%12===0)fs.writeFileSync(path.join(dir,'progress'),String(i));
  }
  fs.closeSync(file);
  app.exit(0);
}).catch(fail);
