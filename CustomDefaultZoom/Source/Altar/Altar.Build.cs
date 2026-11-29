using UnrealBuildTool;

public class Altar : ModuleRules
{
	public Altar(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "InputCore", "UMG", "SlateCore", "EnhancedInput", "GameplayTags", "CommonUI" });
	}
}
