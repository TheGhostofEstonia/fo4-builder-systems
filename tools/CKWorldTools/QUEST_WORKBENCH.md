# Quest Workbench

A C++ authoring panel inside Creation Kit, built on the existing CK World Tools bridge. It reuses CK's quest pages, reference picker, scene/dialogue stage fields and fragment compiler.

## Visual quest workspace

The workbench now opens a persistent visual graph alongside the existing native quest window. Use the graph button in Quest Workbench. The graph is an **authoring workspace**: CK continues to own the actual quest, alias, dialogue, scene, condition and script records. Adding a draft graph node does not silently create or overwrite a native record.

The workspace includes:

- Stage, objective, alias, scene, dialogue, condition, action and note nodes.
- Dragging nodes, multiple selection, panning, zooming and search.
- Flow, True, False and Data connections. Data links and dropped cards attach targets to compatible actions.
- A property inspector with friendly target choices, native indices and explicit Papyrus bindings.
- Subgraph copy/paste with new internal IDs and repaired internal links, reusable blocks, a station journey template, undo/redo and saved workspaces.
- **Build quest from outline** (Blocks...): type the quest as short lines and get wired stages, objectives, actions and conditions in one undo step.
- **Build sequence from task list** (Blocks...): enter task titles without outline syntax to generate numbered stages, objectives, ordered completion/show actions and optional quest endings.
- **Instance selected block / Insert reusable block** (Blocks...): preview fresh numbers and a binding prefix before adding an independent quest section. Clipboard graph pastes and the journey example use the same reviewed import.
- **Native build checklist** (Find tools...): one ordered list of every stage, objective, alias, scene, script property and stage fragment to create in CK.
- Validation issues that focus the relevant node, plus fragment preview and guarded insertion into a native quest-stage fragment.
- Recovery of unsaved work, including native quest-window closure. Recovery restores authoring data; it never applies changes to native CK fields automatically.

### Find tools and work with an assistant

**Find tools...** (or **Ctrl+K**) opens a searchable task launcher with explanations and keyboard navigation. It includes rescue/escort, investigation and journey/defense task starters, plus direct access to building, reuse, fragment checking, layout, coverage, native comparison and change review. Search by what you want to do, select a result and press Enter.

The assistant can now create, inspect, extend, annotate, rename and export saved quest workspaces using the installed **QuestAuthor.exe**. It generates an editable `.ckquest` workspace, a native build checklist, individual stage fragments and a JSON report. Revisions go into new folders so earlier work is preserved. Dialogue drafts and design notes can be attached to a stage as planning cards. See [the assistant workflow and command reference](QUEST_ASSISTANT.md).

Give the assistant the quest premise, objectives, important choices, failure rules and any known native records. It can turn those instructions into a workshop project and iterate on the saved result. Native CK records, event triggers and property assignments still need completion in CK. The command-line tool does not read unsaved graph edits or native quest state.

Use the workbench's page import to bring existing rows from the current native **Quest Stages** or **Quest Objectives** page into the graph. Pinned cards also enter the graph. **Native editor...** navigates to the matching native page and selects an existing stage/objective. If a draft target does not yet exist, create it with CK's normal New command and import it; the graph reports the missing target instead of guessing an internal record-creation call.

### Actions and their targets

| Action | Target / binding | Generated Quest-context effect |
| --- | --- | --- |
| Set stage | Stage node | `SetStage(index)` |
| Show / complete / fail objective | Objective node | The corresponding `SetObjective...` call |
| Hide objective | Objective node | `SetObjectiveDisplayed(index, false)` |
| Start / stop scene | Scene node with a Scene property name | `SceneProperty.Start()` / `.Stop()` |
| Force alias | Alias node plus an ObjectReference property on the action | `Alias_Name.ForceRefTo(ReferenceProperty)` |
| Clear alias | Alias node | `Alias_Name.Clear()`; the native alias must permit clearing |
| Complete all / fail all objectives | None | `CompleteAllObjectives()` / `FailAllObjectives()` |
| Complete quest | None | `CompleteQuest()`: flags the quest completed; it does not stop it |
| Stop quest | None | `Stop()` |
| Custom fragment | Explicit author-written source | Included in the preview for CK to compile |

The quest-level actions call installed `Quest.psc` functions directly, so walkthrough, coverage and the checklist understand them; previously they needed custom source. The Action target selector is disabled for actions that take no target.

Scene bindings are Papyrus **property names**, not scene display labels. Alias bindings are native alias names; code uses CK's `Alias_` property convention. Reference cards contain native picker labels, not script variables: forcing an alias also requires an explicitly named ObjectReference property. The generated preview lists the required properties as comments. Assign those properties and alias fill methods in CK's native dialogs.

Condition nodes contain a single Papyrus Boolean expression. Their True and False outputs generate the corresponding conditional action paths. Native full CTDA conditions, packages, scene phases, response/voice settings and all other advanced options remain available through their original CK editors.

**Flow links are not implicit stage changes.** A visual link to another stage does not immediately execute that stage. Use a Set stage action for an explicit script transition, or bind the next stage card to a native scene/dialogue completion field. This prevents a diagram from racing through every quest stage without waiting for player actions.

### Build a sequence from task titles

Open **Blocks... > Build sequence from task list...** and write one task per line, for example:

```
Meet the informant
Recover the holotape
Return to the informant
```

Choose the first stage, first objective and spacing. With the defaults, the tasks use stages/objectives 10, 20 and 30. Each stage completes the previous task's objective before showing its own. **Complete quest on success** adds stage 40, which completes objective 30 and calls `CompleteQuest()`. Turn that option off when building a middle section of a larger quest.

**Failure ending: fail all + stop quest** adds a separate terminal stage with `FailAllObjectives()` and `Stop()`. It has no incoming normal-flow link; connect an explicit failure route yourself. Both ending options affect the whole quest.

**Preview** shows the generated native build checklist and fragments. **Apply to graph** adds the reviewed result in one undo step and selects its nodes. Existing numbers are never overwritten: a collision refuses the sequence and asks for another starting number or spacing. Up to 512 tasks can be built at once, within the graph's normal limits. Changing settings invalidates the preview; changing the source graph requires reopening the builder.

Stage links describe the native event progression. The builder does not create event triggers or advance stages automatically. Create the listed native records and connect dialogue, scene, alias or other native events to the intended stages in CK.

### Reuse independent quest sections

Select a complete section, including the stage/objective/alias/scene cards its actions target, then choose **Blocks... > Instance selected block...**. Alternatively save a selection as a reusable `.ckquest` block and use **Insert reusable block...**, or paste a copied graph selection with Ctrl+V.

Choose the starting stage/objective numbers, spacing and **Binding prefix**, such as `Chapter2_`. Preview lists every reassigned index and binding. Number allocation follows the chosen spacing and skips occupied numbers. Imported aliases receive unused native indices; internal action targets keep pointing to their imported cards. Alias, Scene and ObjectReference bindings receive the prefix together: `Guard` becomes alias `Chapter2_Guard`, and known `Alias_Guard` source uses become `Alias_Chapter2_Guard`. Existing destination cards, bindings and connections are preserved.

Identifier rewriting respects strings, comments and identifier boundaries. Ambiguous local declarations, foreign members and named argument labels remain for manual review. Raw numeric references in custom code, notes or link labels are not rewritten. Actions whose targets were outside the copied selection need retargeting after import; their fragments remain blocked until the missing targets are resolved. Cross-quest blocks also need review of native ownership and reference cards.

Each import requires a preview, commits one undo step and selects the imported nodes. A changed graph invalidates its preview. Create and bind the corresponding native CK records using the build checklist. **Open recovery snapshot...** restores the original recovery document with its numbers and bindings as one undoable replacement; recovery is not imported as a new block instance.

Very large sections with hundreds of distinct bindings can take several seconds to preview. Smaller reusable sections keep iteration quick.

### Build a quest from an outline

**Blocks... > Build quest from outline...** opens a text editor prefilled with a commented example. Write one directive per line; indentation is optional and keywords are case-insensitive:

```
alias Informant Informant
stage 10 Meet the informant
  show 10 Talk to the informant
  start scene MeetingScene Informant briefing
stage 20 Recover the holotape
  complete 10
  show 20 Find the holotape
stage 30 Return with the holotape
  complete 20
  if Alias_Informant.GetActorReference().IsDead()
    setstage 50
  else
    show 30 Give the holotape to the informant
  endif
stage 40 Holotape delivered
  complete 30
  complete quest
  end
stage 50 The informant is dead
  fail all
  stop quest
  end
```

| Directive | Effect |
| --- | --- |
| `stage <index> [title]` | Create or reuse a stage; following lines attach to it. The first stage of an empty graph becomes the entry. |
| `end` | Mark the current stage terminal. |
| `objective <index> [title]` | Declare an objective; the title is its display text. |
| `show`, `complete`, `fail`, `hide <index> [title]` | Objective action; creates the objective if needed. |
| `complete all`, `fail all`, `complete quest`, `stop quest` | Quest-level action. |
| `setstage <index>` (or `set stage`) | SetStage action. The stage must be declared in the outline or already be in the graph, so typos are caught. |
| `start scene <Property> [title]`, `stop scene <Property>` | Scene action; creates the Scene card by property name. |
| `alias <Name> [title]` | Declare an alias. |
| `force <Alias> <RefProperty>`, `clear <Alias>` | Alias action. |
| `if <expression>` / `elseif <expression>` / `else` / `endif` | Conditions with True/False branches; they can nest. One `endif` closes the entire `elseif` chain. |
| `next <stage index>` | Explicit stage planning destination, including forward references. Repeat it for multiple possible destinations. It does not generate `SetStage` and must be outside an `if`. |
| `papyrus <source>` | One line of custom source. |
| `; text` or `# text` | Comment. |

**Check** reports every problem with its line number and changes nothing. **Apply** adds all new cards in one undo step, selects them and arranges them with the dependency layout beside the existing graph. Any problem refuses the whole outline.

**Load outline...** and **Save outline...** exchange UTF-8 text files, including assistant-authored instructions. Loading fills the editor without changing the graph; use Check and Apply to build it.

Existing stages and objectives are matched by index and aliases and scenes by name (case-insensitive). Existing titles are kept. An action identical to one already on the same stage or branch is reused, so you can extend the outline and apply it again. The outline text is kept while the graph stays open.

Each stage gets planning links to its `setstage` targets. A stage with explicit `next` lines gets those planning destinations; otherwise, unless marked `end`, it gets a link to the next declared stage. Reapplying an outline is additive: existing graph links remain, so remove an obsolete planning link explicitly if you change an earlier plan. Like every Flow link between stages these describe the plan; they never execute anything.

For example, use `next 30` and `next 50` after `stage 10` to plan two possible native event outcomes without accidentally linking stage 10 to a nearby stage 20. Use `elseif` when alternatives are mutually exclusive:

```
stage 30 Decide the outcome
  if GetStageDone(15)
    setstage 40
  elseif GetStageDone(20)
    setstage 50
  else
    show 30 Find another route
  endif
stage 40 Peaceful outcome
  end
stage 50 Hostile outcome
  end
```

### Native build checklist

**Find tools... > Native build checklist...** turns the whole graph into one ordered text checklist:

1. Quest stages, with hints for graph entry stages (the stage's Run On Start flag) and terminal stages (a Complete Quest / Fail Quest log entry, unless the fragment already completes or stops the quest).
2. Objectives with their display text.
3. Aliases with their forced reference or a reminder to choose a fill type, scenes by property name, and dialogue nodes still to author.
4. Fragment script properties merged across all stages. CK keeps one fragment script per quest, so a property name that is a Scene in one stage and an ObjectReference in another is flagged here. The single-fragment preview cannot see that conflict.
5. Every stage fragment in stage order, ready to paste.
6. Review items: validation issues, actions or conditions not attached to any stage (no fragment would contain them), objectives no graph action ever shows, and conditions or custom source that may need extra properties.

**Refresh** regenerates the checklist from the current graph. **Copy all** and **Save as text...** (UTF-8) export it. The checklist only reads the graph: it never reads or writes native CK records. If the graph has validation errors, fragments and properties are left out until those errors are fixed.

### Native authoring workflow

1. Open or create a named quest in CK. Create the required native stages, objectives, aliases and scenes using their existing dialogs.
2. Open Quest Workbench and its graph. Import existing stage/objective rows, build a draft from an outline, or use the journey template and match its indices to the native records.
3. Pin references from the native picker and drag cards onto graph aliases/actions. To apply a reference in CK, open its native picker first, then use the existing card binding workflow below.
4. Connect explicit actions and conditions. Use **Native editor...** for the complete alias, scene and dialogue editors. A stage card can bind a scene/response completion to the next stage.
5. Open **Find tools... > Native build checklist...** for the full list of records, properties and fragments, or select a graph stage/action and preview its fragment. Open the destination native **Quest Stages** fragment, then insert from the preview. Insertion checks the current owning quest and field lifetime, preserves existing text and uses native undo. It does not navigate away from or replace the destination fragment.
6. Compile with CK, configure required properties, and finish native Apply/OK and Save normally. Save the graph workspace separately to retain layout, notes and reusable blocks.

Graph validation catches duplicate native indices, missing/wrong-type action targets, malformed bindings, invalid condition expressions and action/condition cycles. Reachability warnings describe only explicit graph links; external Papyrus, Story Manager and native dialogue can legitimately reach other stages. Incomplete graph drafts can be saved, but invalid generated actions are blocked from fragment export. Custom source and native property assignments still need CK's compiler and runtime validation.

The bundled `projects/QuestGraphExamples/StationJourney.ckquest` uses Editor ID `CKWTStationJourney`. Use the built-in journey template to start the same layout for another named quest, or import it as a reusable block. The example is an authoring template, not an installed playable quest; its native records and property assignments are created through CK.

### Preflight, walkthrough and native comparison

The fragment preview now includes a **Papyrus preflight** command, a typed property dependency checklist and compiler diagnostics linked to graph nodes. It runs the installed Bethesda compiler in an isolated temporary workspace, using a generated Quest wrapper. It never replaces a native QF script or installs the resulting PEX. Required Scene, ObjectReference and ReferenceAlias properties are listed with their graph uses; incompatible uses of the same property name are refused. Conditions and custom source can require additional identifiers whose types the graph cannot infer.

Preflight checks the captured fragment's syntax and types in that wrapper. A pass does not establish native property assignment, engine behavior or the correctness of arbitrary custom code. Use CK's normal Compile, Apply and Save for the actual fragment. Reopen the preview after editing the graph: results and error navigation belong to the captured snapshot. Closing the preview cancels its owned compiler process.

**Walkthrough...** opens an offline, immutable copy of the selected stage/action flow. Step through declared actions and choose True or False for each condition. The trace shows requested objective, quest, scene, alias and stage effects. It pauses for native operations, including Stop quest, and stops at arbitrary custom source. After a SetStage request, continue the current fragment or explicitly enter the requested stage as a separate authoring step. Ordinary graph links never enter stages automatically. This is a flow review, not a Papyrus VM or a prediction of event ordering. Reopen the walkthrough to inspect later graph edits.

**Compare CK page...** compares graph indices against the currently visible, verified native Quest Stages or Quest Objectives page. It reports indices present in both, graph drafts absent from that page, and native rows with no graph node. An empty verified page is a valid comparison. Refresh reads the current page again; **Import missing native rows** reads again before adding draft nodes in one undo step. It preserves existing nodes, positions and action targets and never deletes, renumbers or writes native records. Index matches establish current presence, not stable record identity or proof of a renumber. Double-click a graph row to focus it; refresh first if the graph changed.

### Advanced authoring tools

The graph toolbar's **Find tools...** launcher includes the advanced authoring tools and native build checklist described above. Each tool opens an immutable preview. Applying a layout, refactor or merge commits one graph undo step; a changed or closed source graph invalidates its preview. None of these tools writes native CK records.

- **Review changes and affected fragments...** compares the last saved graph with the current graph. It separates layout changes from authoring changes and identifies affected fragment roots. The report can focus surviving graph nodes. This compares authoring workspaces, not the ESP's saved state.
- **Arrange graph dependencies...** previews a deterministic layout based on flow and data dependencies, including cyclic stage plans. It can arrange the graph or the selected scope while keeping other nodes fixed. It preserves graph IDs, connections, execution order and bindings.
- **Rename / renumber graph bindings...** previews a selected stage/objective index change or an alias/property rename. Typed uses are updated together. Identifier rewrites in conditions and custom fragments respect comments, strings and identifier boundaries. Foreign member names, named arguments and possible local shadow declarations are preserved for manual review. Numeric references embedded in arbitrary custom code and native CK assignments also need manual review. Make the corresponding native edits in CK before compiling the actual quest.
- **Analyze branch coverage...** explores bounded combinations of manual condition choices and provides witness traces. It distinguishes visited branches, branches outside the analyzed explicit flow, and exploration stopped by custom source or limits. It reports potentially conflicting objective requests on an explored path. It does not evaluate Papyrus expressions, prove gameplay reachability or simulate native events.
- **Merge another workspace (three-way)...** asks for the common ancestor `.ckquest` file and the incoming edited file; the open graph supplies the local version. Independent changes can be combined; conflicting fields, deletion/edit conflicts, concurrent graph-ID additions and ordering conflicts need explicit review. Resolve conflicts and inspect the result before applying. Keep the actual shared ancestor: a matching quest name alone does not prove that independently created graph IDs refer to the same authoring nodes. Merge reads its input files without changing them. Use Ctrl+Shift+S (Save As) to preserve the local workspace under a new filename; normal Save writes the current workspace file.

### Editing and recovery controls

Graph files and reusable blocks use `.ckquest`. The **Blocks...** menu provides task sequences, outlines, the journey template and selection block operations. Graph Ctrl+V opens the independent-block preview; card pastes keep their existing direct behavior. Drag output pins to input pins, or select a source, Ctrl-select a destination and use **Link** with the chosen link kind. Drop Data connections onto compatible actions to set their target; the inspector lists targets by name rather than requiring internal IDs.

With the canvas focused, Ctrl+C/V copies/pastes selected nodes, Ctrl+Z/Y undoes/redoes, Ctrl+A selects all and Delete removes the selection. Ctrl+S saves; Ctrl+Shift+S chooses another file. Ctrl+F focuses search, and Enter cycles matches. Text fields keep their normal text-copy and undo behavior. Select a validation issue to read its full message in the status area; double-click it to focus the node.

Unsaved graphs have periodic recovery under `%LOCALAPPDATA%\CKWorldTools\QuestGraph\Recovery\<QuestEditorID>.ckquest`. Reopening offers recovery explicitly. If forced closure cannot write recovery, the graph detaches from native editing so it can still be saved elsewhere; its native callbacks are disabled. Recovery never changes native quest records. Keep normal CK saves as well as workspace saves.

## Open it

1. Start the editor with `CKWorldTools.exe` in the Fallout 4 directory so the bridge is attached.
2. Open or create a quest normally in CK and give it an Editor ID.
3. On **Quest Data**, click **Quest Workbench...**. The main **CK WORLD TOOLS > Quest Workbench...** command can reopen the current workbench.

The page selector navigates the existing native quest tabs. All advanced fields, conditions, aliases, dialogue, scenes, scripts and voice tools remain in those tabs and their normal dialogs.

## Reuse data with cards

| Card | Pin it from | Use it in |
| --- | --- | --- |
| Stage | Select a row in CK's Quest Stages list; click **Pin selected stage**. | Drag to a native **Set parent quest stage** selector in a scene, response or supported phase/timer dialog. A confirmed quest-stage fragment also accepts a minimal `SetStage` insertion. |
| Objective | Select a row in Quest Objectives; click **Pin selected objective**. | Choose **Show**, **Complete** or **Fail objective** in the workbench, then drop into that quest's stage fragment. |
| Placed reference | In a quest alias, open **Select Forced Reference**, select a cell/reference, then click **Pin reference from picker** in the workbench. | Open another native **Choose Reference** picker and drop the card on its Reference selector. CK's OK/Cancel and alias validation still finish the assignment. |

Select a card and use **Copy card / Paste card** or **Ctrl+C / Ctrl+V** in the tray. A supported native field also accepts a copied card with **Ctrl+V**. For keyboard use, focus the native destination, return to the workbench, select a card and click **Bind / insert at last native field**.

Cards use bounded Unicode text and contain quest-local IDs or the native cell/reference display context. They never contain CK pointers or serialized native quest objects. Reference names must resolve to one exact current entry; renamed, missing or ambiguous items are refused.

## Dialogue and existing fragments

Open scenes and responses through their owning quest. A stage card selects an existing native stage entry and the native **Set parent quest stage** mode. It does not add a competing runtime script.

If an endpoint already uses **Run fragment**, the workbench leaves it active and directs you to its native editor. It does not silently replace your logic. Stage/objective cards from another quest are rejected.

Objective calls are inserted only into a confirmed **Quest Stages** fragment, where the generated script extends Quest. Existing text, including selected text, is preserved; the edit uses the native undo buffer. Click CK's **Compile**, then use the normal Apply/OK and Save workflow. The workbench does not compile or save records automatically.

**Stage indices and objective indices are independent.** Setting stage20 does not automatically show or complete objective20. Branches, repeated stages and conditional log entries keep their native behavior.

## Copy full scene actions and conditions

CK already has native action/track/response and condition clipboards. In a scene, right-click the selected action or track to use native Copy/Paste. Use the native condition list's Copy, Copy All and Paste commands for complete conditions. Those preserve richer native data than a single stage/reference card. The workbench's **Native clipboard help** button reminds you where to find them.

## Compatibility and boundaries

The adapter checks native control classes, labels, quest ownership, UI thread, handle lifetimes and current selections before changing a draft field. It tracks the stable quest window across tab-control recreation. Read-only native original/working-copy accessors and typed Scene/INFO/Topic parent links verify the record identity and actual owning Quest FormID. These reads require the exact executable hash, accessor bytes and form vtables; zero identities and unsupported contexts are refused. It targets the observed English CK1.11.137 dialog contracts. Unsupported builds/layouts keep normal native editing.

Scenes/INFOs opened directly from other editor windows may lack a provable quest-owner chain. Reopen them through their quest before using card binding. A current native combo must contain the requested stage/reference. Stage65535 is CK's None sentinel and is not assigned as a stage.

The card tray remains temporary for the open quest window. The visual workspace has separate persistent authoring files and recovery data. These files do not replace the native ESP quest format or introduce a competing quest runtime. Whole-workspace loading is scoped to its quest; reusable blocks can be pasted into another quest with fresh graph IDs and explicit native rebinding.

## Research

This design follows installed Bethesda `Quest.psc`, `Alias.psc`, `Scene.psc` and `TopicInfo.psc`, the [xEdit Fallout 4 record definitions](https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsFO4.pas), and resources/handlers in this installed CK executable. Detailed local research and exact artifact identities are retained at `C:\Users\taavi\source\fo4-roadmap-work\quest-authoring`.
