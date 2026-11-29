#include "DccMcpLiveCanvas.h"

#include "Dom/JsonObject.h"
#include "Runtime/Launch/Resources/Version.h"

#if ENGINE_MAJOR_VERSION > 5 || (ENGINE_MAJOR_VERSION == 5 && ENGINE_MINOR_VERSION >= 9)
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "Framework/Application/SlateApplication.h"
#include "Framework/Docking/TabManager.h"
#include "GraphEditor.h"
#include "Misc/AutomationTest.h"
#include "UObject/Package.h"
#include "Widgets/Docking/SDockTab.h"

namespace
{
    constexpr int32 MaxNodes = 400;
    constexpr int32 MaxLinks = 800;

    UEdGraph* FindCanvasGraph(const TSharedRef<SWidget>& Widget)
    {
        if (!Widget->GetVisibility().IsVisible())
        {
            return nullptr;
        }
        if (Widget->GetType() == FName(TEXT("SGraphEditor")))
        {
            UEdGraph* Graph = StaticCastSharedRef<SGraphEditor>(Widget)->GetCurrentGraph();
            if (Graph && Graph->GetClass()->GetPathName() ==
                TEXT("/Script/UnrealCanvasGraphEditor.UnrealCanvasBoardGraph"))
            {
                return Graph;
            }
        }
        FChildren* Children = Widget->GetChildren();
        for (int32 Index = 0; Children && Index < Children->Num(); ++Index)
        {
            if (UEdGraph* Graph = FindCanvasGraph(Children->GetChildAt(Index)))
            {
                return Graph;
            }
        }
        return nullptr;
    }

    TArray<TSharedPtr<FJsonValue>> Pair(int32 X, int32 Y)
    {
        return { MakeShared<FJsonValueNumber>(X), MakeShared<FJsonValueNumber>(Y) };
    }

    TSharedRef<FJsonObject> ProjectGraph(const UEdGraph& Graph)
    {
        TArray<TSharedPtr<FJsonValue>> Nodes;
        TMap<const UEdGraphNode*, FString> Ids;
        for (const UEdGraphNode* Node : Graph.Nodes)
        {
            if (Nodes.Num() == MaxNodes)
            {
                break;
            }
            if (!Node)
            {
                continue;
            }
            const FString Id = Node->GetName();
            Ids.Add(Node, Id);
            const TSharedRef<FJsonObject> Record = MakeShared<FJsonObject>();
            Record->SetStringField(TEXT("id"), Id);
            Record->SetStringField(TEXT("title"), Node->GetNodeTitle(ENodeTitleType::ListView).ToString().Left(96));
            Record->SetArrayField(TEXT("position"), Pair(
                FMath::Clamp(Node->NodePosX, -1000000, 1000000),
                FMath::Clamp(Node->NodePosY, -1000000, 1000000)));
            Record->SetArrayField(TEXT("size"), Pair(
                Node->NodeWidth > 0 ? FMath::Min(Node->NodeWidth, 10000) : 160,
                Node->NodeHeight > 0 ? FMath::Min(Node->NodeHeight, 10000) : 80));
            Nodes.Add(MakeShared<FJsonValueObject>(Record));
        }

        TArray<TSharedPtr<FJsonValue>> Links;
        for (const TPair<const UEdGraphNode*, FString>& From : Ids)
        {
            for (const UEdGraphPin* Pin : From.Key->Pins)
            {
                if (!Pin || Pin->Direction != EGPD_Output)
                {
                    continue;
                }
                for (const UEdGraphPin* Target : Pin->LinkedTo)
                {
                    if (Links.Num() == MaxLinks)
                    {
                        break;
                    }
                    const FString* To = Target ? Ids.Find(Target->GetOwningNode()) : nullptr;
                    if (To)
                    {
                        const TSharedRef<FJsonObject> Record = MakeShared<FJsonObject>();
                        Record->SetStringField(TEXT("source"), From.Value);
                        Record->SetStringField(TEXT("target"), *To);
                        Links.Add(MakeShared<FJsonValueObject>(Record));
                    }
                }
            }
        }
        const TSharedRef<FJsonObject> Canvas = MakeShared<FJsonObject>();
        Canvas->SetStringField(TEXT("document_id"), Graph.GetName());
        Canvas->SetArrayField(TEXT("nodes"), MoveTemp(Nodes));
        Canvas->SetArrayField(TEXT("links"), MoveTemp(Links));
        return Canvas;
    }
}

#if WITH_DEV_AUTOMATION_TESTS
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FDccMcpLiveCanvasTest, "DccMcp.Unreal.LiveCanvas",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FDccMcpLiveCanvasTest::RunTest(const FString& Parameters)
{
    UClass* BoardClass = FindObject<UClass>(nullptr, TEXT("/Script/UnrealCanvasGraphEditor.UnrealCanvasBoardGraph"));
    if (!BoardClass)
    {
        AddInfo(TEXT("Unreal Canvas Graph is disabled for this project."));
        return true;
    }
    UEdGraph* Board = NewObject<UEdGraph>(GetTransientPackage(), BoardClass);
    UEdGraphNode* Input = NewObject<UEdGraphNode>(Board);
    UEdGraphNode* Output = NewObject<UEdGraphNode>(Board);
    Input->NodePosX = 30;
    Input->NodeWidth = 180;
    Board->Nodes.Add(Input);
    Board->Nodes.Add(Output);
    UEdGraphPin* SourcePin = Input->CreatePin(EGPD_Output, TEXT("float"), TEXT("Value"));
    UEdGraphPin* TargetPin = Output->CreatePin(EGPD_Input, TEXT("float"), TEXT("Value"));
    SourcePin->MakeLinkTo(TargetPin);

    const TSharedRef<SGraphEditor> View = SNew(SGraphEditor).GraphToEdit(Board);
    TestTrue(TEXT("A native Canvas Graph Editor projects its current board"), FindCanvasGraph(View) == Board);
    const TSharedRef<FJsonObject> First = ProjectGraph(*Board);
    TestEqual(TEXT("Both nodes are present"), First->GetArrayField(TEXT("nodes")).Num(), 2);
    TestEqual(TEXT("Output links are emitted once"), First->GetArrayField(TEXT("links")).Num(), 1);

    Input->NodePosX = 75;
    const TSharedRef<FJsonObject> Updated = ProjectGraph(*Board);
    const auto& Node = Updated->GetArrayField(TEXT("nodes"))[0]->AsObject();
    TestEqual(TEXT("A layout edit updates the projection"), Node->GetArrayField(TEXT("position"))[0]->AsNumber(), 75.0);
    TestEqual(TEXT("Layout edits retain the current document identity"),
        Updated->GetStringField(TEXT("document_id")), First->GetStringField(TEXT("document_id")));

    UEdGraph* Next = NewObject<UEdGraph>(GetTransientPackage(), BoardClass);
    const TSharedRef<SGraphEditor> NextView = SNew(SGraphEditor).GraphToEdit(Next);
    TestTrue(TEXT("A second view reads its own board"), FindCanvasGraph(NextView) == Next);
    TestNotEqual(TEXT("A second board has a different identity"),
        ProjectGraph(*Next)->GetStringField(TEXT("document_id")), First->GetStringField(TEXT("document_id")));
    return true;
}
#endif
#endif

TSharedRef<FJsonObject> DccMcpLiveCanvas::Read()
{
    const TSharedRef<FJsonObject> Snapshot = MakeShared<FJsonObject>();
#if ENGINE_MAJOR_VERSION > 5 || (ENGINE_MAJOR_VERSION == 5 && ENGINE_MINOR_VERSION >= 9)
    if (IsInGameThread() && FSlateApplication::IsInitialized() && !IsRunningCommandlet())
    {
        const TSharedPtr<SDockTab> Tab = FGlobalTabmanager::Get()->FindExistingLiveTab(
            FName(TEXT("UnrealCanvasNativeCanvas")));
        if (Tab && Tab->IsForeground())
        {
            if (const UEdGraph* Graph = FindCanvasGraph(Tab->GetContent()))
            {
                Snapshot->SetStringField(TEXT("status"), TEXT("live"));
                Snapshot->SetObjectField(TEXT("canvas"), ProjectGraph(*Graph));
                return Snapshot;
            }
        }
    }
#endif
    Snapshot->SetStringField(TEXT("status"), TEXT("idle"));
    Snapshot->SetField(TEXT("canvas"), MakeShared<FJsonValueNull>());
    return Snapshot;
}
