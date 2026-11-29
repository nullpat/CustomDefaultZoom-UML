using UnrealBuildTool;
using System.Collections.Generic;

public class CustomDefaultZoomTarget : TargetRules
{
	public CustomDefaultZoomTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V4;
		IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_3;
		ExtraModuleNames.AddRange(new string[] { "CustomDefaultZoom", "Altar" });
	}
}
