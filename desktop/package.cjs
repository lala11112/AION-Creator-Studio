const fs = require('node:fs');
const path = require('node:path');
const { packager } = require('@electron/packager');

(async () => {
  const root = path.resolve(__dirname,'..');
  const backend = path.join(root,'dist','AionBackend');
  if(!fs.existsSync(path.join(backend,'AionBackend.exe'))) throw Error('Build the Python backend first.');
  fs.writeFileSync(path.join(__dirname,'local-config.json'),JSON.stringify({projectRoot:path.resolve(root,'..')},null,2));
  const destinations=await packager({dir:__dirname,name:'AION Creator Studio',platform:'win32',arch:'x64',
    out:path.join(__dirname,'dist'),overwrite:true,asar:true,prune:true,
    executableName:'AION Creator Studio',appBundleId:'kr.aion.creatorstudio',
    extraResource:[backend],ignore:[/^\/dist($|\/)/,/^\/package\.cjs$/, /^\/node_modules($|\/)/, /^\/(notify|cli)\.test\.cjs$/],
    win32metadata:{CompanyName:'AION',FileDescription:'AION Creator Studio',ProductName:'AION Creator Studio'}});
  // The resource directory is kept under a stable sidecar name.
  for(const dest of destinations){
    const resources=path.join(dest,'resources');
    fs.renameSync(path.join(resources,'AionBackend'),path.join(resources,'backend'));
  }
  console.log(JSON.stringify({destinations}));
})().catch(error=>{console.error(error.message);process.exitCode=1;});
