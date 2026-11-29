Build tools

For the full walkthrough, open COOKING.txt in the kit's top folder.
Run the commands below from that folder.

Get the Python and PowerShell scripts from
https://github.com/LorexValkin/UnblivionModLoaderPython
and follow DOWNLOAD-TOOLS.txt before running the commands below.

Cook-Mod.ps1

Cooks the assets listed in your config, packs the .pak, .ucas and .utoc
files, creates the discovery pak and writes checksums for the release.
Requires PowerShell 7, Unreal Engine 5.3.2 and retoc.

Copy cooker\mod.example.json to cooker\mod.json, then edit the paths and package
lists for your project. Close the editor and from your project root run:

  pwsh -File cooker\Cook-Mod.ps1 -Config cooker\mod.json

Use a new output folder for each build. The script refuses to overwrite an
existing one. It keeps the cook log, packing files and other build output
under _build in the release folder.

List every asset your mod needs in packages. The cooker uses
-CookSinglePackageNoRefs to avoid including the game's content through
dependencies. It copies each cooked package with its .uexp and .ubulk
files, where present; the .uasset or .umap header alone is not enough.

An editor error code does not always mean the requested packages failed
to cook. The script reports the code and checks the output packages.
Read _build\cook.log if the build fails or reports errors.

Package-Discovery.ps1

Builds a discovery pak from cooked package headers if you handle the rest
of the build yourself. Requires PowerShell 7 and UnrealPak.exe.

For a mod info asset, the discovery pak's mount point must be Content/Mods/.
If it mounts deeper, such as Content/Mods/MyMod/, the loader won't find it.
Cook-Mod.ps1 runs this tool for you and sets the mount point.

esp_to_syncmapping.py

Reads your plugin and creates CSV rows for an ST_SyncMapping DataTable.
Requires Python 3.10 or newer.

  python cooker\esp_to_syncmapping.py MyMod.esp --out rows.csv --asset-root /Game/Mods/MyMod/Forms

Check the proposed asset paths and remove rows your mod does not need.
Import the CSV into an ST_SyncMapping DataTable in Unreal, then set the
mod info asset's SyncTable to that table. Use --fill-from rows.csv when
generating it again to keep asset paths you have already corrected.

verify_mod.py

Checks the release's files, discovery pak mount, container packages and
checksums. Requires Python 3.10 or newer.

  python cooker\verify_mod.py "D:\MyModProject\Release\MyMod-1.0" --expect /Game/Mods/MyMod/DA_MyModModInfo

This catches packaging mistakes. You still need to try the mod in game.

tes4_plugin.py

The plugin reader used by esp_to_syncmapping.py. It reads TES4 records
and subrecords without changing the plugin. Requires Python 3.10 or newer.

Share the finished mod

Zip the release folder's OblivionRemastered folder. Do not include _build.
These tools do not install anything in the game folder; install your test
copy yourself with the game closed.
