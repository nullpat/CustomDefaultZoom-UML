#pragma once
#include "CoreMinimal.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/HUD.h"
#include "Blueprint/UserWidget.h"
#include "Components/CanvasPanelSlot.h"
#include "GameplayTagContainer.h"
#include "CommonActivatableWidget.h"
#include "Widgets/CommonActivatableWidgetContainer.h"
#include "AltarStubs.generated.h"

class UVLegacyMapMenu;

UCLASS(BlueprintType)
class ALTAR_API UVViewModelBase : public UObject
{
	GENERATED_BODY()
};

UCLASS(BlueprintType)
class ALTAR_API UVPlayerMenuViewModel : public UVViewModelBase
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, Category = "Altar")
	bool IsVisible() const { return false; }

	UFUNCTION(BlueprintCallable, Category = "Altar")
	uint8 GetCurrentPage() const { return 0; }
};

UCLASS(BlueprintType)
class ALTAR_API UVMapMenuViewModel : public UVViewModelBase
{
	GENERATED_BODY()
public:
	UPROPERTY(BlueprintReadOnly, Category = "Altar")
	uint8 CurrentPage = 0;
};

UCLASS(BlueprintType)
class ALTAR_API AVEnhancedAltarPlayerController : public APlayerController
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, Category = "Altar")
	void OpenMapMenuInput_Pressed() {}
};

UCLASS(BlueprintType)
class ALTAR_API UVPrimaryGameLayout : public UUserWidget
{
	GENERATED_BODY()
public:
	UPROPERTY(BlueprintReadOnly, Category = "Altar")
	TMap<FGameplayTag, TObjectPtr<UCommonActivatableWidgetContainerBase>> Layers;
};

UCLASS(BlueprintType)
class ALTAR_API AVAltarHud : public AHUD
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, Category = "Altar")
	UVPrimaryGameLayout* GetPrimaryGameLayout() const { return nullptr; }
};

UCLASS(BlueprintType)
class ALTAR_API UVLegacyPlayerMenu : public UCommonActivatableWidget
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, BlueprintImplementableEvent, Category = "Altar")
	UVPlayerMenuViewModel* GetViewModelRef() const;

	UFUNCTION(BlueprintCallable, BlueprintImplementableEvent, Category = "Altar")
	UVLegacyMapMenu* GetMapMenu() const;

	UFUNCTION(BlueprintCallable, BlueprintImplementableEvent, Category = "Altar")
	void CloseMenu();
};

UCLASS(BlueprintType)
class ALTAR_API UVLegacyMapMenu : public UUserWidget
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, BlueprintImplementableEvent, Category = "Altar")
	void RequestSwitchPage(uint8 Page);

	UFUNCTION(BlueprintCallable, Category = "Altar")
	UUserWidget* GetWorldMapPage() const { return nullptr; }
};

UCLASS(BlueprintType)
class ALTAR_API UVAltarNavigableSlider : public UUserWidget
{
	GENERATED_BODY()
public:
	UFUNCTION(BlueprintCallable, Category = "Altar")
	void SetValue(float Value) {}
};

UCLASS(BlueprintType)
class ALTAR_API UVModern_NavigableMapWidget : public UUserWidget
{
	GENERATED_BODY()
public:
	UPROPERTY(BlueprintReadWrite, Category = "Altar")
	FVector2D AdditionalDragOffset = FVector2D::ZeroVector;

	UPROPERTY(BlueprintReadOnly, Category = "Altar")
	TObjectPtr<UCanvasPanelSlot> CachedMapSlot = nullptr;

	UFUNCTION(BlueprintCallable, Category = "Altar")
	FVector2D GetOriginalMapSize() const { return FVector2D::ZeroVector; }

	UFUNCTION(BlueprintCallable, Category = "Altar")
	bool GetIsPaintSpaceGeometryValid() const { return false; }

	UFUNCTION(BlueprintCallable, Category = "Altar")
	FVector2D GetPlayerPosition() const { return FVector2D::ZeroVector; }

	UFUNCTION(BlueprintCallable, Category = "Altar")
	float GetCurrentZoomValue() const { return 1.0f; }

	UFUNCTION(BlueprintCallable, Category = "Altar")
	void SetMapZoom(float Zoom, bool bSmooth) {}
};
