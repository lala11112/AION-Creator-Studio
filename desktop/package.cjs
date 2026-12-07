const fs = require('node:fs');
const path = require('node:path');
const { packager } = require('@electron/packager');

(async () => {
  const root = path.resolve(__dirname,'..');
  // The engine: the official Python and the app's source, put together by tools/build_engine.py.
  const backend = path.join(root,'dist','AionEngine');
  if(!fs.existsSync(path.join(backend,'python','python.exe'))) throw Error('Build the engine first: python tools/build_engine.py');
  // node package.cjs [folder] [--release]
  // folder: another output folder, so a build can be made while the installed app is open.
  // --release: a build for other PCs. It leaves out this PC's project folder, so every PC keeps its data in its
  // own app-data folder (main.cjs) even when it happens to have a folder of the same name.
  const given = process.argv.slice(2);
  const folder = given.find(value => !value.startsWith('--'));
  const out = folder ? path.resolve(folder) : path.join(__dirname,'dist');
  const local = {projectRoot:path.resolve(root,'..')};
  const configPath = path.join(__dirname,'local-config.json');
  fs.writeFileSync(configPath,JSON.stringify(given.includes('--release') ? {} : local,null,2));
  const destinations=await packager({dir:__dirname,name:'AION Creator Studio',platform:'win32',arch:'x64',
    out,overwrite:true,asar:true,prune:true,icon:path.join(__dirname,'icon.ico'),
    executableName:'AION Creator Studio',appBundleId:'kr.aion.creatorstudio',
    extraResource:[backend],ignore:[/^\/dist($|\/)/,/^\/package\.cjs$/, /^\/node_modules($|\/)/, /^\/(notify|cli|engine)\.test\.cjs$/, /^\/icon\.ico$/],
    win32metadata:{CompanyName:'AION',FileDescription:'AION Creator Studio',ProductName:'AION Creator Studio'}});
  // The resource directory is kept under a stable sidecar name.
  for(const dest of destinations){
    const resources=path.join(dest,'resources');
    fs.renameSync(path.join(resources,'AionEngine'),path.join(resources,'backend'));
  }
  fs.writeFileSync(configPath,JSON.stringify(local,null,2));
  console.log(JSON.stringify({destinations}));
})().catch(error=>{console.error(error.message);process.exitCode=1;});
