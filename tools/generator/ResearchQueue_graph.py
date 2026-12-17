"""Research Queue v1.0 BP_MapLoad generator. Header notes below are from early versions; see docs/widgets.md for the current widgets.

ResearchQueue BP_MapLoad, milestone 2: Shift+click queue on tech cards, auto-start, saved queue, tint.

Generated with bpgraph.py. Paste into Content/Mods/ResearchQueue/BP_MapLoad's EventGraph (replace the probe).
Create these BP_MapLoad variables first (exact names, types):
  Queue       String (Array)        AllTechs  String (Array)     OptKeys  String (Array)
  LastActive  String                SeenActive String            Shown    String      QText String
  PopIndex    Integer               Panel     WBP_ResearchQueue (Object Reference)
  Beat        Integer               OnTree    Boolean            TreeNow  Boolean
  Pushed      String                MoveKey   String             FromIdx, ToIdx  Integer
  Avail       String (Array)        ReqOK     Boolean            RowList  WBP_QueueRow (Object Reference, Array)
And a widget blueprint /Game/Mods/ResearchQueue/WBP_ResearchQueue with ComboBoxString AddBox, ComboBoxString RemoveBox,
TextBlock QueueText (all 'Is Variable').

Flow (v5): our own panel adds/removes queue entries; the actor auto-starts the next researchable queued tech
  BeginPlay  -> bind ModAPI.onLoadingFinished -> Ready
  Ready      -> Queue = saved "a,b,c"; timers Fast (0.1 s) and Slow (0.5 s)
  OnCardAction(HudAction) [bound on every widget whose class name has "Tech"]
      startResearch + no Shift -> LastActive = key (normal click)
      startResearch + Shift    -> toggle key in Queue, remember the hovered card, save,
                                  ExpectKey = key, RestoreTo = LastActive (undo the game's switch)
  Fast  -> if RestoreTo set: when active == ExpectKey start RestoreTo again (or give up after 60 frames)
           else if active != None: LastActive = active
           else: start the first queued tech that is researchable now
  Slow  -> drop one finished tech from Queue; bind OnCardAction on new tech widgets; tint queued cards
"""
import os, sys
_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, '..', 'scripts')]
from bpgraph import (BOOL, EXEC, STR, INT, TEXT, Graph, Node, cls, obj, struct, array_of, by_ref)

ACTOR = cls('/Script/Engine.Actor')
MODAPI = '/Script/SystemCore.ModAPI'
ARCO = '/Script/ProjectArco.ArcoSystems'
AWB = '/Script/ProjectArco.ArcoWidgetBase'
UW = '/Script/UMG.UserWidget'
PCP = '/Script/ProjectArco.PlayerController_Play'
KSL = cls('/Script/Engine.KismetSystemLibrary')
KML = cls('/Script/Engine.KismetMathLibrary')
STRLIB = cls('/Script/Engine.KismetStringLibrary')
ARR = cls('/Script/Engine.KismetArrayLibrary')
GS = cls('/Script/Engine.GameplayStatics')
WBL = cls('/Script/UMG.WidgetBlueprintLibrary')
INPUT = cls('/Script/Engine.KismetInputLibrary')
NAME = {'PinCategory': 'name'}
INT64 = {'PinCategory': 'int64'}
REAL = {'PinCategory': 'real', 'PinSubCategory': 'float'}
DELEGATE = {'PinCategory': 'delegate'}
TIMER_DELEGATE = {'PinCategory': 'delegate',
                  'PinSubCategoryMemberReference': '(MemberParent="/Script/CoreUObject.Package\'/Script/Engine\'",MemberName="TimerDynamicDelegate__DelegateSignature")'}
HUDACTION = struct('/Script/ProjectArco.HudAction')
RSTATE = struct('/Script/ProjectArco.ResearchState')
COLOR = struct('/Script/CoreUObject.LinearColor')
MODKEYS = struct('/Script/Engine.SlateModifierKeysState')
OBJ = obj('/Script/CoreUObject.Object')
STRS = array_of(STR)
NAMES = array_of(NAME)
AWBS = array_of(obj(AWB))
UWS = array_of(obj(UW))
TINT = '(R=0.450000,G=0.750000,B=1.000000,A=1.000000)'
WHITE = '(R=1.000000,G=1.000000,B=1.000000,A=1.000000)'
MOD_ID = 'ResearchQueue'
VIS = {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/UMG.ESlateVisibility'"}
TTV = '/Script/ProjectArco.UI_TechTreeView'
WID = '/Script/UMG.Widget'

g = Graph()
L = g.link

# ---------------------------------------------------------------- helpers
def custom_event(name, x, y, params=()):
    n = Node(g, 'K2Node_CustomEvent', {'CustomFunctionName': f'"{name}"'}, x, y)
    n.user_pins = params
    n.pin('OutputDelegate', DELEGATE, output=True).pin('then', EXEC, output=True)
    for pname, t in params:
        n.pin(pname, t, output=True)
    return n

def add_delegate(owner_class, member, x, y):
    return (Node(g, 'K2Node_AddDelegate',
                 {'DelegateReference': f'(MemberParent="{cls(owner_class)}",MemberName="{member}")'}, x, y)
            .pin('execute', EXEC).pin('then', EXEC, output=True)
            .pin('self', obj(owner_class)).pin('Delegate', DELEGATE))

def self_pin(x, y):
    return g.self_ref(x, y)['self']

def pure(lib, fn, x, y, inputs, out_t):
    """Pure call. inputs: list of (name, type, pin_or_literal)."""
    n = g.call(lib, fn, x, y, pure=True,
               inputs=[(nm, t, v if isinstance(v, str) else None) for nm, t, v in inputs],
               outputs=[('ReturnValue', out_t)])
    for nm, t, v in inputs:
        if v is not None and not isinstance(v, str):
            L(v, n[nm])
    return n['ReturnValue']

def arr(fn, x, y, inputs, out_t=None, impure=False):
    n = g.call(ARR, fn, x, y, pure=not impure,
               inputs=[(nm, t, v if isinstance(v, str) else None) for nm, t, v in inputs],
               outputs=[('ReturnValue', out_t)] if out_t else [])
    for nm, t, v in inputs:
        if v is not None and not isinstance(v, str):
            L(v, n[nm])
    return n

def var(name, t, x, y):
    return g.get_var(name, t, x, y)[name]

def setv(name, t, x, y, value=None):
    """value: pin or literal. Returns node (execute/then)."""
    n = g.set_var(name, t, x, y, default=value if isinstance(value, str) else None)
    if value is not None and not isinstance(value, str):
        L(value, n[name])
    return n

def mod_api(x, y):
    return pure(cls(MODAPI), 'GetModAPI', x, y, [('WorldContext', OBJ, self_pin(x - 160, y + 40))], obj(MODAPI))

def concat(parts, x, y):
    cur = None
    for i, p in enumerate(parts):
        if cur is None:
            cur = pure(STRLIB, 'Concat_StrStr', x, y, [('A', STR, p), ('B', STR, '')], STR) if isinstance(p, str) else p
            continue
        cur = pure(STRLIB, 'Concat_StrStr', x + 220 * i, y, [('A', STR, cur), ('B', STR, p)], STR)
    return cur

def log(msg_pin, x, y):
    n = g.member_call(MODAPI, 'LogMessage', x, y, inputs=[('WorldContext', OBJ), ('Msg', STR), ('doPrependDate', BOOL, 'true')])
    L(mod_api(x - 260, y + 160), n['self'])
    L(self_pin(x - 160, y + 240), n['WorldContext'])
    L(msg_pin, n['Msg'])
    return n

def n2s(pin, x, y):
    return pure(STRLIB, 'Conv_NameToString', x, y, [('InName', NAME, pin)], STR)

def s2n(pin, x, y):
    return pure(STRLIB, 'Conv_StringToName', x, y, [('InString', STR, pin)], NAME)

def str_eq(a, b, x, y, neg=False):
    return pure(STRLIB, 'NotEqual_StrStr' if neg else 'EqualEqual_StrStr', x, y, [('A', STR, a), ('B', STR, b)], BOOL)

def AND(a, b, x, y):
    return pure(KML, 'BooleanAND', x, y, [('A', BOOL, a), ('B', BOOL, b)], BOOL)

def branch(exec_from, cond, x, y):
    b = g.branch(x, y)
    if exec_from is not None:
        L(exec_from, b['execute'])
    L(cond, b['Condition'])
    return b

def chain(*nodes):
    """Link then->execute along a list of impure nodes."""
    for a, b in zip(nodes, nodes[1:]):
        L(a['then'], b['execute'])
    return nodes[-1]

def sequence(n, x, y):
    s = Node(g, 'K2Node_ExecutionSequence', {}, x, y).pin('execute', EXEC)
    for i in range(n):
        s.pin(f'then_{i}', EXEC, output=True)
    return s

MACROS = "/Engine/EditorBlueprintResources/StandardMacros.StandardMacros"
def foreach(elem_t, x, y, brk=False):
    name = 'ForEachLoopWithBreak' if brk else 'ForEachLoop'
    wild = ','.join(f'{k}="{v}"' for k, v in elem_t.items())
    n = Node(g, 'K2Node_MacroInstance', {
        'MacroGraphReference': f'(MacroGraph="/Script/Engine.EdGraph\'{MACROS}:{name}\'",GraphBlueprint="/Script/Engine.Blueprint\'{MACROS}\'")',
        'ResolvedWildcardType': f'({wild})'}, x, y)
    n.pin('Exec', EXEC).pin('Array', by_ref(array_of(elem_t)))
    if brk:
        n.pin('Break', EXEC)
    n.pin('LoopBody', EXEC, output=True).pin('Array Element', elem_t, output=True) \
     .pin('Array Index', INT, output=True).pin('Completed', EXEC, output=True)
    return n

def arco_sys(x, y):
    """Impure GetArcoSys. Returns node (execute/then/ReturnValue)."""
    return g.call(cls(ARCO), 'GetArcoSys', x, y, outputs=[('out_isValid', BOOL), ('ReturnValue', obj(ARCO))])

def active_research(arco_pin, x, y):
    rs = g.get_member_var(cls(ARCO), 'm_researchState', RSTATE, obj(ARCO), x, y)
    L(arco_pin, rs['self'])
    b = (Node(g, 'K2Node_BreakStruct', {'StructType': "/Script/CoreUObject.ScriptStruct'/Script/ProjectArco.ResearchState'"}, x + 250, y)
         .pin('ResearchState', RSTATE).pin('activeResearch', NAME, output=True))
    L(rs['m_researchState'], b['ResearchState'])
    return n2s(b['activeResearch'], x + 500, y)

def start_research(key_pin, x, y):
    """GetPlayerController(0) -> cast PlayerController_Play -> HandleHudAction(startResearch, key). Returns (first, last)."""
    pc = pure(GS, 'GetPlayerController', x, y + 150, [('WorldContextObject', OBJ, self_pin(x - 160, y + 190)), ('PlayerIndex', INT, '0')],
              obj('/Script/Engine.PlayerController'))
    cast = g.obj_cast(PCP, x + 250, y)
    L(pc, cast['Object'])
    mk = (Node(g, 'K2Node_MakeStruct', {'StructType': "/Script/CoreUObject.ScriptStruct'/Script/ProjectArco.HudAction'"}, x + 250, y + 250)
          .pin('action', STR, default='startResearch').pin('paramName', NAME).pin('HudAction', HUDACTION, output=True))
    L(s2n(key_pin, x, y + 300), mk['paramName'])
    call = g.member_call(PCP, 'HandleHudAction', x + 550, y, inputs=[('HudAction', HUDACTION)])
    L(cast['AsPlayerController_Play'], call['self'])
    L(mk['HudAction'], call['HudAction'])
    L(cast['then'], call['execute'])
    return cast, call

def save_queue(x, y):
    n = g.member_call(MODAPI, 'WriteModSaveData', x, y,
                      inputs=[('WorldContext', OBJ), ('modId', STR, MOD_ID), ('Key', STR, 'Queue'), ('Value', STR)],
                      outputs=[('ReturnValue', BOOL)])
    L(mod_api(x - 260, y + 200), n['self'])
    L(self_pin(x - 160, y + 280), n['WorldContext'])
    L(pure(STRLIB, 'JoinStringArray', x - 250, y + 350, [('SourceArray', by_ref(STRS), var('Queue', STRS, x - 450, y + 350)), ('Separator', STR, ',')], STR),
      n['Value'])
    return n

def queue_str(x, y):
    return pure(STRLIB, 'JoinStringArray', x, y, [('SourceArray', by_ref(STRS), var('Queue', STRS, x - 200, y)), ('Separator', STR, ',')], STR)

def frame(x, y):
    return pure(KSL, 'GetFrameCount', x, y, [], INT64)

def tech_widgets(x, y, wcls=AWB):
    """Impure GetAllWidgetsOfClass(wcls, TopLevelOnly=false)."""
    n = g.call(cls('/Script/UMG.WidgetBlueprintLibrary'), 'GetAllWidgetsOfClass', x, y,
               inputs=[('WorldContextObject', OBJ), ('TopLevelOnly', BOOL)],
               outputs=[('FoundWidgets', array_of(obj(wcls)))])
    n.pin('WidgetClass', {'PinCategory': 'class', 'PinSubCategoryObject': f"/Script/CoreUObject.Class'{UW}'"}, default_object=wcls)
    L(self_pin(x - 160, y + 120), n['WorldContextObject'])
    # A literal node: a plain pin default gets reset to the C++ default (true) on paste.
    L(pure(KSL, 'MakeLiteralBool', x - 200, y + 200, [('Value', BOOL, 'false')], BOOL), n['TopLevelOnly'])
    return n

def class_has(obj_pin, sub, x, y):
    c = pure(GS, 'GetObjectClass', x, y, [('Object', OBJ, obj_pin)],
             {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/CoreUObject.Object'"})
    nm = pure(KSL, 'GetClassDisplayName', x + 220, y, [('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/CoreUObject.Object'"}, c)], STR)
    return pure(STRLIB, 'Contains', x + 440, y, [('SearchIn', STR, nm), ('Substring', STR, sub), ('bUseCase', BOOL, 'false'), ('bSearchFromEnd', BOOL, 'false')], BOOL)

# ================================================================ v5: queue panel
# The game handles tech card clicks natively (decompiled TechEntry_V2 / ArcoView_TechTree2), out of Blueprint's
# reach, so the queue is driven from our own widget WBP_ResearchQueue (AddBox, RemoveBox, QueueText).
WBP = '/Game/Mods/ResearchQueue/WBP_ResearchQueue.WBP_ResearchQueue_C'
WBP_T = {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/UMG.WidgetBlueprintGeneratedClass'{WBP}'"}
WBP_CLS = f"/Script/UMG.WidgetBlueprintGeneratedClass'{WBP}'"
COMBO = '/Script/UMG.ComboBoxString'
ROW = '/Game/Mods/ResearchQueue/WBP_QueueRow.WBP_QueueRow_C'
ROW_T = {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/UMG.WidgetBlueprintGeneratedClass'{ROW}'"}
ROW_CLS = f"/Script/UMG.WidgetBlueprintGeneratedClass'{ROW}'"
ROWS_T = array_of(ROW_T)
BUTTON = '/Script/UMG.Button'
ARCO_BTN = '/Game/UI/Arco_Button_CommonRound.Arco_Button_CommonRound_C'
ARCO_BTN_CLS = f"/Script/UMG.WidgetBlueprintGeneratedClass'{ARCO_BTN}'"
ARCO_BTN_T = {'PinCategory': 'object', 'PinSubCategoryObject': ARCO_BTN_CLS}
PICK = '/Game/Mods/ResearchQueue/WBP_PickRow.WBP_PickRow_C'
PICK_CLS = f"/Script/UMG.WidgetBlueprintGeneratedClass'{PICK}'"
PICK_T = {'PinCategory': 'object', 'PinSubCategoryObject': PICK_CLS}
PICKS_T = array_of(PICK_T)
PLAYHUD = '/Game/UI/BP_PlayHud.BP_PlayHud_C'
PLAYHUD_CLS = f"/Script/UMG.WidgetBlueprintGeneratedClass'{PLAYHUD}'"
PLAYHUD_T = {'PinCategory': 'object', 'PinSubCategoryObject': PLAYHUD_CLS}
V2D = struct('/Script/CoreUObject.Vector2D')
DBL = {'PinCategory': 'real', 'PinSubCategory': 'double'}
def arco_clicked(x, y):
    # bind a game Arco_Button_CommonRound's OnClicked (no parameters)
    return (Node(g, 'K2Node_AddDelegate', {'DelegateReference': f'(MemberParent="{ARCO_BTN_CLS}",MemberName="OnClicked")'}, x, y)
            .pin('execute', EXEC).pin('then', EXEC, output=True).pin('self', ARCO_BTN_T).pin('Delegate', DELEGATE))
VBOX = '/Script/UMG.VerticalBox'
TEXTBLOCK = '/Script/UMG.TextBlock'
SELINFO = {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/SlateCore.ESelectInfo'"}
GI = cls('/Script/ProjectArco.ArcoGameInstance')
LOC = cls('/Script/SystemCore.LocManager')
TECHS = "unlock.smallwarehouse=,unlock.stairs=,unlock.tinyhouse1=,unlock.house1=,unlock.rowhouse1=,unlock.charcoalfurnace=,unlock.mushroom=unlock.farming,unlock.organizedHeating=unlock.charcoalfurnace,unlock.fishery=unlock.charcoalfurnace,unlock.flaxspinner=,unlock.slide=,unlock.triagebeds=,unlock.bridge_medium=,unlock.oresmelter=unlock.charcoalfurnace,unlock.signpost=,unlock.windsock=,unlock.chimes=,unlock.netter=unlock.flaxspinner,unlock.toolmaker=unlock.oresmelter,unlock.raftdock=unlock.flaxspinner,unlock.coalsifter=unlock.waterpumping+unlock.researchTier1,unlock.fastfloor=unlock.researchTier1,unlock.researchTier1=,unlock.tinyhouse2=unlock.researchTier1,unlock.wheat=unlock.farming+unlock.researchTier1,unlock.house2=unlock.researchTier1,unlock.rowhouse2=unlock.researchTier1,unlock.furnitureMaker=unlock.researchTier1,unlock.mill=unlock.wheat+unlock.researchTier1,unlock.navalfishingdock=unlock.smallshipyard+unlock.researchTier1,unlock.showers=unlock.waterpumping+unlock.researchTier1,unlock.stonestairs=unlock.researchTier1,unlock.waterPumping=unlock.oresmelter+unlock.researchTier1,unlock.fabric=unlock.flaxspinner+unlock.weaver+unlock.researchTier1,unlock.bakery=unlock.mill+unlock.charcoalfurnace+unlock.researchTier1,unlock.elevator=unlock.flaxspinner+unlock.researchTier1,unlock.guanoCollection=unlock.navalfishingdock+unlock.researchTier1,unlock.oceanvoid=unlock.waterPumping+unlock.researchTier1,unlock.supplier=unlock.researchTier1,unlock.textiles=unlock.fabric+unlock.researchTier1,unlock.aimBasic=unlock.oresmelter+unlock.researchTier1,unlock.bedding=unlock.supplier+unlock.textiles+unlock.researchTier1,unlock.navaltradeDock=unlock.navalfishingdock+unlock.researchTier1,unlock.recipe.bronzesmelter=unlock.oresmelter+unlock.researchTier1,unlock.stewery=unlock.waterpumping+unlock.charcoalfurnace+unlock.researchTier1,unlock.laboratory=unlock.triagebeds+unlock.waterpumping+unlock.researchTier1,unlock.mediumwarehouse=unlock.researchTier1,unlock.navalStorageDock=unlock.smallshipyard+unlock.researchTier1,unlock.smallstatue=unlock.researchTier1,unlock.tablesalt=unlock.coalsifter+unlock.researchTier1,unlock.cannery=unlock.recipe.bronzesmelter+unlock.researchTier1,unlock.constructionyard=unlock.researchTier1,unlock.heater=unlock.organizedHeating+unlock.oresmelter+unlock.researchTier1,unlock.mushroomstew=unlock.stewery+unlock.mushroom+unlock.mill+unlock.researchTier1,unlock.waterstatue=unlock.waterpumping+unlock.researchTier1,unlock.firetongs=unlock.toolmaker+unlock.recipe.bronzesmelter+unlock.researchTier1,unlock.anchoredplatform=unlock.researchTier1,unlock.nails=unlock.toolmaker+unlock.recipe.bronzesmelter+unlock.researchTier1,unlock.ship_tier1_B=unlock.smallshipyard+unlock.researchTier1,unlock.potashProcessing=unlock.coalsifter+unlock.researchTier2,unlock.researchTier2=unlock.researchTier1,unlock.steam=unlock.recipe.ironsmelting+unlock.waterPumping+unlock.organizedHeating+unlock.researchTier2,unlock.aimAdvanced=unlock.aimBasic+unlock.researchTier2,unlock.aim.oceanDump=unlock.aimAdvanced+unlock.researchTier2,unlock.largewarehouse=unlock.researchTier2,unlock.cottongin=unlock.fabric+unlock.researchTier2,unlock.furniture=unlock.supplier+unlock.furnitureMaker+unlock.nails+unlock.researchTier2,unlock.jumppad=unlock.steam+unlock.researchTier2,unlock.radiator=unlock.steam+unlock.researchTier2,unlock.railTech=unlock.recipe.ironsmelting+unlock.researchTier2,unlock.tea=unlock.farming+unlock.researchTier2,unlock.valves=unlock.waterPumping+unlock.steam+unlock.researchTier2,unlock.oilpress=unlock.steam+unlock.researchTier2,unlock.tearoaster=unlock.tea+unlock.charcoalfurnace+unlock.researchTier2,unlock.bathhouse=unlock.waterpumping+unlock.steam+unlock.researchTier2,unlock.apothecary=unlock.laboratory+unlock.mushroom+unlock.researchTier2,unlock.fishskewers=unlock.fishery+unlock.mushroom+unlock.researchTier2,unlock.fancyeatery=unlock.researchTier2,unlock.recipe.ironsmelting=unlock.charcoalfurnace+unlock.researchTier2,unlock.stonedec_fullarch=unlock.researchTier2,unlock.blacksmith=unlock.recipe.ironsmelting+unlock.researchTier2,unlock.civicoffice=unlock.townhall+unlock.researchTier2,unlock.jampastry=unlock.bakery+unlock.researchTier2,unlock.recipe.goldsmelter=unlock.oresmelter+unlock.researchTier2,unlock.ship_tier1_C=unlock.smallshipyard+unlock.researchTier2,unlock.recipe.bronze_cannonball=unlock.cannonDefenses+unlock.researchTier2,unlock.harbormaster=unlock.smallshipyard+unlock.researchTier2,unlock.researchTier3=unlock.researchTier2,unlock.spice=unlock.farming+unlock.researchTier3,unlock.finekitchen=unlock.spicegrinder+unlock.fishskewers+unlock.mushroomstew+unlock.jampastry+unlock.researchTier3,unlock.giantwarehouse=unlock.researchTier3,unlock.recipe.steelsmelting=unlock.recipe.ironsmelting+unlock.researchTier3,unlock.soap=unlock.laboratory+unlock.oilpress+unlock.researchTier3,unlock.spicegrinder=unlock.spice+unlock.researchTier3,unlock.navalwarDock=unlock.largeshipyard+unlock.researchTier3,unlock.rail_steambooster=unlock.railTech+unlock.steam+unlock.researchTier3,unlock.steamengine=unlock.steam+unlock.researchTier3,unlock.precisionscales=unlock.blacksmith+unlock.recipe.steelsmelting+unlock.researchTier3,unlock.taxoffice=unlock.townhall+unlock.researchTier3,unlock.steelplates=unlock.blacksmith+unlock.recipe.steelsmelting+unlock.researchTier3,unlock.largeshipyard=unlock.cannonDefenses+unlock.researchTier3,unlock.finetea=unlock.tearoaster+unlock.spice+unlock.researchTier3,unlock.machinist=unlock.recipe.steelsmelting+unlock.recipe.bronzesmelter+unlock.oilpress+unlock.researchTier3,unlock.ship_tier2_B=unlock.largeshipyard+unlock.researchTier3"   # researchable, visible techs from TechUnlocksV2, by tier

def panel(x, y):
    return var('Panel', WBP_T, x, y)
def panel_part(name, t, x, y):
    n = g.get_member_var(WBP_CLS, name, obj(t), WBP_T, x, y)
    L(panel(x - 180, y + 30), n['self'])
    return n[name]
def loc_key(key_pin, x, y):
    """Impure ArcoGameInstance.GetTechUnlockLocKey(self, key). Returns node (execute/then/ReturnValue)."""
    n = g.call(GI, 'GetTechUnlockLocKey', x, y, inputs=[('Context', OBJ), ('unlockKey', NAME)], outputs=[('ReturnValue', NAME)])
    L(self_pin(x - 160, y + 120), n['Context'])
    L(s2n(key_pin, x - 200, y + 180), n['unlockKey'])
    return n
def word(locname_pin, x, y):
    return pure(LOC, 'GetWordFromKey', x, y, [('Key', NAME, locname_pin)], STR)
def combo_call(part, fn, x, y, inputs=()):
    n = g.member_call(COMBO, fn, x, y, inputs=[(a, t, v if isinstance(v, str) else None) for a, t, v in inputs])
    L(panel_part(part, COMBO, x - 250, y + 150), n['self'])
    for a, t, v in inputs:
        if v is not None and not isinstance(v, str): L(v, n[a])
    return n

# ================================================================ BeginPlay / Ready
begin = g.event(ACTOR, 'ReceiveBeginPlay', 0, 0)
twp = g.member_call('/Script/Engine.Actor', 'SetTickableWhenPaused', 150, -250, inputs=[('bTickableWhenPaused', BOOL, 'true')])
L(self_pin(0, -150), twp['self'])
bind_ready = add_delegate(MODAPI, 'onLoadingFinished', 400, 0)
ready = custom_event('Ready', 0, 300)
L(begin['then'], twp['execute']); L(twp['then'], bind_ready['execute'])
L(mod_api(200, 160), bind_ready['self'])
L(ready['OutputDelegate'], bind_ready['Delegate'])

read = g.member_call(MODAPI, 'ReadModSaveData', 300, 500,
                     inputs=[('WorldContext', OBJ), ('modId', STR, MOD_ID), ('Key', STR, 'Queue'), ('fallbackValue', STR, '')],
                     outputs=[('ReturnValue', STR)])
L(mod_api(100, 600), read['self']); L(self_pin(150, 700), read['WorldContext'])
set_q = setv('Queue', STRS, 800, 300, pure(STRLIB, 'ParseIntoArray', 550, 500, [('SourceString', STR, read['ReturnValue']), ('Delimiter', STR, ','), ('CullEmptyStrings', BOOL, 'true')], STRS))
set_all = setv('AllTechs', STRS, 1050, 300, pure(STRLIB, 'ParseIntoArray', 850, 500, [('SourceString', STR, TECHS), ('Delimiter', STR, ','), ('CullEmptyStrings', BOOL, 'true')], STRS))
set_pi = setv('PopIndex', INT, 1300, 300, '0')
set_sh = setv('Shown', STR, 1500, 300, '-')
cw = (Node(g, 'K2Node_CreateWidget', {}, 1700, 300, module='UMGEditor')
      .pin('execute', EXEC).pin('then', EXEC, output=True)
      .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/UMG.UserWidget'"}, default_object=WBP)
      .pin('OwningPlayer', obj('/Script/Engine.PlayerController'))
      .pin('ReturnValue', WBP_T, output=True))
L(pure(GS, 'GetPlayerController', 1500, 500, [('WorldContextObject', OBJ, self_pin(1350, 550)), ('PlayerIndex', INT, '0')], obj('/Script/Engine.PlayerController')), cw['OwningPlayer'])
set_p = setv('Panel', WBP_T, 2000, 300, cw['ReturnValue'])
ok0 = setv('OptKeys', STRS, 3000, 300)
L(g.make_array(STR, [], 2850, 450)['Array'], ok0['OptKeys'])
on_pick = custom_event('OnPick', 0, 5000)
on_tog = custom_event('OnTogglePick', 0, 4700)
b_tog = arco_clicked(3500, 300)
l_ready = log(concat(['[ResearchQueue] v1.0 ready, queue=', queue_str(3900, 650)], 4100, 650), 4000, 300)
hide0 = g.member_call('/Script/UMG.Widget', 'SetVisibility', 2350, 150, inputs=[('InVisibility', VIS, 'Collapsed')])
L(panel(2200, 100), hide0['self'])
ot0 = setv('OnTree', BOOL, 2450, 150, 'false')
addbtn = g.get_member_var(WBP_CLS, 'AddBtn', ARCO_BTN_T, WBP_T, 3300, 450)
L(panel(3150, 480), addbtn['self']); L(addbtn['AddBtn'], b_tog['self']); L(on_tog['OutputDelegate'], b_tog['Delegate'])
pk0 = g.get_member_var(WBP_CLS, 'PickBox', obj('/Script/UMG.Widget'), WBP_T, 3500, 600)
L(panel(3350, 630), pk0['self'])
pk_hide = g.member_call('/Script/UMG.Widget', 'SetVisibility', 3750, 300, inputs=[('InVisibility', VIS, 'Collapsed')])
L(pk0['PickBox'], pk_hide['self'])
mounted0 = setv('Mounted', BOOL, 2550, 150, 'false')
chain(ready, read, set_q, set_all, set_pi, set_sh, cw, set_p, hide0, ot0, mounted0, ok0, b_tog, pk_hide, l_ready)

# ================================================================ Tick
tick = g.event(ACTOR, 'ReceiveTick', 0, 800, outputs=[('DeltaSeconds', REAL)])
tseq = sequence(5, 150, 800)
L(tick['then'], tseq['execute'])

# ---- 0) track research, auto-start the next queued tech when idle
arco = arco_sys(250, 900)
L(tseq['then_0'], arco['execute'])
active = active_research(arco['ReturnValue'], 250, 1100)
b_chg = branch(arco['then'], str_eq(active, var('SeenActive', STR, 1100, 1000), 1300, 1000, neg=True), 1500, 900)
set_seen = setv('SeenActive', STR, 1750, 850, active)
set_last = setv('LastActive', STR, 2000, 850, active)
l_now = log(concat(['[ResearchQueue] researching ', active], 2250, 1000), 2250, 850)
L(b_chg['then'], set_seen['execute']); chain(set_seen, set_last, l_now)
# only while unpaused: the sim applies research changes on its own tick, so starting while paused would repeat every frame
paused = pure(GS, 'IsGamePaused', 1100, 1350, [('WorldContextObject', OBJ, self_pin(950, 1400))], BOOL)
# queue #1 is the active research: start it once whenever the top of the queue changes (Pushed guards repeats)
# first queued key without indexing an empty array: Split(Join(Queue)+",", ",").LeftS
top_sp = g.call(STRLIB, 'Split', 700, 1550, pure=True,
            inputs=[('SourceString', STR), ('InStr', STR, ','),
                    ('SearchCase', {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/CoreUObject.ESearchCase'"}, 'IgnoreCase'),
                    ('SearchDir', {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/CoreUObject.ESearchDir'"}, 'FromStart')],
            outputs=[('LeftS', STR), ('RightS', STR), ('ReturnValue', BOOL)])
L(concat([queue_str(300, 1550), ','], 500, 1550), top_sp['SourceString'])
top = {'Output': top_sp['LeftS']}
top_ok = AND(AND(str_eq(top['Output'], '', 900, 1650, neg=True),
                 str_eq(top['Output'], var('Pushed', STR, 900, 1750), 1100, 1700, neg=True), 1300, 1650),
             arr('Array_Contains', 1100, 1800, [('TargetArray', by_ref(STRS), var('Avail', STRS, 900, 1850)), ('ItemToFind', by_ref(STR), top['Output'])], BOOL)['ReturnValue'], 1400, 1700)
b_top = branch(b_chg['else'], top_ok, 1450, 1550)
set_push = setv('Pushed', STR, 1700, 1550, top['Output'])
L(b_top['then'], set_push['execute'])
b_diff = branch(set_push['then'], str_eq(top['Output'], active, 1800, 1700, neg=True), 1950, 1550)
cast_t, call_t = start_research(top['Output'], 2200, 1550)
L(b_diff['then'], cast_t['execute'])
l_top = log(concat(['[ResearchQueue] switching to queue #1: ', top['Output']], 2900, 1700), 2900, 1550)
L(call_t['then'], l_top['execute'])
b_none = branch(b_top['else'], AND(str_eq(active, 'None', 1300, 1250), pure(KML, 'Not_PreBool', 1300, 1350, [('A', BOOL, paused)], BOOL), 1450, 1300), 1500, 1200)
loop_q = foreach(STR, 1800, 1200, brk=True)
L(b_none['then'], loop_q['Exec'])
L(var('Queue', STRS, 1600, 1350), loop_q['Array'])
can = arr('Array_Contains', 2100, 1450, [('TargetArray', by_ref(STRS), var('Avail', STRS, 1900, 1500)), ('ItemToFind', by_ref(STR), loop_q['Array Element'])], BOOL)
b_can = branch(loop_q['LoopBody'], can['ReturnValue'], 2350, 1200)
cast_s, call_s = start_research(loop_q['Array Element'], 2600, 1200)
L(b_can['then'], cast_s['execute'])
l_start = log(concat(['[ResearchQueue] starting next queued: ', loop_q['Array Element']], 3300, 1350), 3300, 1200)
L(call_s['then'], l_start['execute'])
L(l_start['then'], loop_q['Break'])

# ---- 1) drop one finished tech from the queue
arco2 = arco_sys(500, 2000)
L(tseq['then_1'], arco2['execute'])
loop_d = foreach(STR, 800, 2000, brk=True)
L(arco2['then'], loop_d['Exec'])
L(var('Queue', STRS, 600, 2150), loop_d['Array'])
has_unlock = g.member_call(ARCO, 'HasUnlock', 1050, 2200, pure=True, inputs=[('Name', NAME)], outputs=[('ReturnValue', BOOL)])
L(arco2['ReturnValue'], has_unlock['self'])
L(s2n(loop_d['Array Element'], 900, 2300), has_unlock['Name'])
b_done = branch(loop_d['LoopBody'], has_unlock['ReturnValue'], 1300, 2000)
rm = arr('Array_RemoveItem', 1550, 2000, [('TargetArray', by_ref(STRS), var('Queue', STRS, 1350, 2150)), ('Item', by_ref(STR), loop_d['Array Element'])], BOOL, impure=True)
L(b_done['then'], rm['execute'])
sv1 = save_queue(1900, 2000)
l_done = log(concat(['[ResearchQueue] finished ', loop_d['Array Element']], 2500, 2150), 2300, 2000)
chain(rm, sv1, l_done)
L(l_done['then'], loop_d['Break'])

# ---- 2) fill AddBox, one tech per tick (keeps every Blueprint call short)
# AllTechs entries are "key=prereq1+prereq2" (prerequisites + research tier gate, from TechUnlocksV2)
pi = var('PopIndex', INT, 300, 2700)
n_all = arr('Array_Length', 300, 2800, [('TargetArray', by_ref(STRS), var('AllTechs', STRS, 100, 2800))], INT)
more = AND(pure(KSL, 'IsValid', 500, 2650, [('Object', OBJ, panel(300, 2600))], BOOL),
           pure(KML, 'Less_IntInt', 500, 2750, [('A', INT, pi), ('B', INT, n_all['ReturnValue'])], BOOL), 700, 2700)
b_more = branch(tseq['then_2'], more, 900, 2600)
ent_t = Node(g, 'K2Node_GetArrayItem', {}, 700, 2950).pin('Array', by_ref(STRS)).pin('Dimension 1', INT).pin('Output', STR, output=True)
L(var('AllTechs', STRS, 500, 2950), ent_t['Array']); L(var('PopIndex', INT, 500, 3000), ent_t['Dimension 1'])
sp = g.call(STRLIB, 'Split', 900, 2950, pure=True,
            inputs=[('SourceString', STR), ('InStr', STR, '='),
                    ('SearchCase', {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/CoreUObject.ESearchCase'"}, 'IgnoreCase'),
                    ('SearchDir', {'PinCategory': 'byte', 'PinSubCategoryObject': "/Script/CoreUObject.Enum'/Script/CoreUObject.ESearchDir'"}, 'FromStart')],
            outputs=[('LeftS', STR), ('RightS', STR), ('ReturnValue', BOOL)])
L(ent_t['Output'], sp['SourceString'])
key2 = sp['LeftS']
arco3 = arco_sys(1100, 2600)
L(b_more['then'], arco3['execute'])
hu_k = g.member_call(ARCO, 'HasUnlock', 1150, 3100, pure=True, inputs=[('Name', NAME)], outputs=[('ReturnValue', BOOL)])
L(arco3['ReturnValue'], hu_k['self']); L(s2n(key2, 1000, 3200), hu_k['Name'])
fresh = AND(pure(KML, 'Not_PreBool', 1350, 3100, [('A', BOOL, hu_k['ReturnValue'])], BOOL),
            str_eq(key2, active_research(arco3['ReturnValue'], 700, 3300), 1350, 3200, neg=True), 1500, 3150)
rq0 = setv('ReqOK', BOOL, 1400, 2600, fresh)
L(arco3['then'], rq0['execute'])
loop_p = foreach(STR, 1650, 2600, brk=True)
L(rq0['then'], loop_p['Exec'])
L(pure(STRLIB, 'ParseIntoArray', 1450, 2800, [('SourceString', STR, sp['RightS']), ('Delimiter', STR, '+'), ('CullEmptyStrings', BOOL, 'true')], STRS), loop_p['Array'])
hu_p = g.member_call(ARCO, 'HasUnlock', 1900, 2800, pure=True, inputs=[('Name', NAME)], outputs=[('ReturnValue', BOOL)])
L(arco3['ReturnValue'], hu_p['self']); L(s2n(loop_p['Array Element'], 1750, 2900), hu_p['Name'])
b_req = branch(loop_p['LoopBody'], hu_p['ReturnValue'], 2100, 2600)
rq1 = setv('ReqOK', BOOL, 2300, 2700, 'false')
L(b_req['else'], rq1['execute']); L(rq1['then'], loop_p['Break'])
b_ok3 = branch(loop_p['Completed'], var('ReqOK', BOOL, 1900, 2500), 2100, 2400)
av_add = arr('Array_Add', 2350, 2400, [('TargetArray', by_ref(STRS), var('Avail', STRS, 2150, 2550)), ('NewItem', by_ref(STR), key2)], INT, impure=True)
L(b_ok3['then'], av_add['execute'])
inq3 = arr('Array_Contains', 2400, 2250, [('TargetArray', by_ref(STRS), var('Queue', STRS, 2200, 2250)), ('ItemToFind', by_ref(STR), key2)], BOOL)
b_nq = branch(av_add['then'], inq3['ReturnValue'], 2650, 2400)
lk = loc_key(key2, 2900, 2400)
L(b_nq['else'], lk['execute'])
cw_pk = (Node(g, 'K2Node_CreateWidget', {}, 3150, 2400, module='UMGEditor')
         .pin('execute', EXEC).pin('then', EXEC, output=True)
         .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/UMG.UserWidget'"}, default_object=PICK)
         .pin('OwningPlayer', obj('/Script/Engine.PlayerController'))
         .pin('ReturnValue', PICK_T, output=True))
L(pure(GS, 'GetPlayerController', 3000, 2650, [('WorldContextObject', OBJ, self_pin(2850, 2700)), ('PlayerIndex', INT, '0')], obj('/Script/Engine.PlayerController')), cw_pk['OwningPlayer'])
pk = cw_pk['ReturnValue']
pk_nt = g.get_member_var(PICK_CLS, 'NameText', obj(TEXTBLOCK), PICK_T, 3300, 2650); L(pk, pk_nt['self'])
pk_st = g.member_call(TEXTBLOCK, 'SetText', 3450, 2400, inputs=[('InText', TEXT)])
L(pk_nt['NameText'], pk_st['self'])
L(pure(cls('/Script/Engine.KismetTextLibrary'), 'Conv_StringToText', 3400, 2750, [('InString', STR, word(lk['ReturnValue'], 3250, 2800))], TEXT), pk_st['InText'])
pk_rows = g.get_member_var(WBP_CLS, 'PickRows', obj(VBOX), WBP_T, 3600, 2650); L(panel(3450, 2700), pk_rows['self'])
pk_add = g.member_call('/Script/UMG.PanelWidget', 'AddChild', 3700, 2400, inputs=[('Content', obj('/Script/UMG.Widget'))], outputs=[('ReturnValue', obj('/Script/UMG.PanelSlot'))])
L(pk_rows['PickRows'], pk_add['self']); L(pk, pk_add['Content'])
pl_add = arr('Array_Add', 3950, 2400, [('TargetArray', by_ref(PICKS_T), var('PickList', PICKS_T, 3800, 2550)), ('NewItem', by_ref(PICK_T), pk)], INT, impure=True)
pk_btn = g.get_member_var(PICK_CLS, 'PickBtn', ARCO_BTN_T, PICK_T, 4100, 2650); L(pk, pk_btn['self'])
pk_bind = arco_clicked(4200, 2400)
L(pk_btn['PickBtn'], pk_bind['self']); L(on_pick['OutputDelegate'], pk_bind['Delegate'])
addk = arr('Array_Add', 4450, 2400, [('TargetArray', by_ref(STRS), var('OptKeys', STRS, 4300, 2550)), ('NewItem', by_ref(STR), key2)], INT, impure=True)
chain(lk, cw_pk, pk_st, pk_add, pl_add, pk_bind, addk)
inc = setv('PopIndex', INT, 3800, 2600, pure(KML, 'Add_IntInt', 3650, 2800, [('A', INT, var('PopIndex', INT, 3500, 2800)), ('B', INT, '1')], INT))
L(addk['then'], inc['execute']); L(b_nq['then'], inc['execute']); L(b_ok3['else'], inc['execute'])
n_all2 = arr('Array_Length', 3900, 2900, [('TargetArray', by_ref(STRS), var('AllTechs', STRS, 3700, 2900))], INT)
b_fin = branch(inc['then'], pure(KML, 'EqualEqual_IntInt', 4100, 2800, [('A', INT, var('PopIndex', INT, 3950, 2800)), ('B', INT, n_all2['ReturnValue'])], BOOL), 4100, 2600)
n_opt = arr('Array_Length', 4200, 3000, [('TargetArray', by_ref(STRS), var('OptKeys', STRS, 4000, 3000))], INT)
l_fin = log(concat(['[ResearchQueue] add list ready: ', pure(STRLIB, 'Conv_IntToString', 4400, 3000, [('inInt', INT, n_opt['ReturnValue'])], STR), ' techs'], 4500, 2950), 4400, 2600)
L(b_fin['then'], l_fin['execute'])

# ---- 3) when the queue changed, rebuild QueueText and RemoveBox
arco4 = arco_sys(300, 3150)
L(tseq['then_3'], arco4['execute'])
sig = concat([queue_str(100, 3500), '|', active_research(arco4['ReturnValue'], -600, 3750)], 500, 3550)
changed = AND(pure(KSL, 'IsValid', 500, 3350, [('Object', OBJ, panel(300, 3300))], BOOL),
              str_eq(sig, var('Shown', STR, 300, 3600), 700, 3500, neg=True), 900, 3400)
b_q = branch(arco4['then'], changed, 900, 3300)
set_shown = setv('Shown', STR, 1100, 3300, sig)
set_txt0 = setv('QText', STR, 1350, 3300, '')
# rebuild AddBox from scratch (tick step 2 refills it)
clr_add2 = g.member_call('/Script/UMG.PanelWidget', 'ClearChildren', 1350, 3050)
pr3 = g.get_member_var(WBP_CLS, 'PickRows', obj(VBOX), WBP_T, 1250, 2900); L(panel(1100, 2900), pr3['self']); L(pr3['PickRows'], clr_add2['self'])
opt02 = arr('Array_Clear', 1600, 3050, [('TargetArray', by_ref(PICKS_T), var('PickList', PICKS_T, 1450, 2950))], impure=True)
ok02 = arr('Array_Clear', 1850, 3050, [('TargetArray', by_ref(STRS), var('OptKeys', STRS, 1700, 2950))], impure=True)
sel02 = setv('PopIndex', INT, 2100, 3050, '0')
pi0 = setv('PopIndex', INT, 2350, 3050, '0')
av_clr = arr('Array_Clear', 2450, 2900, [('TargetArray', by_ref(STRS), var('Avail', STRS, 2300, 2950))], impure=True)
# rows: one WBP_QueueRow per queued tech (name + up / down / remove buttons)
clr_rows = g.member_call('/Script/UMG.PanelWidget', 'ClearChildren', 2600, 3300)
L(panel_part('Rows', VBOX, 2450, 3450), clr_rows['self'])
rl_clr = arr('Array_Clear', 2850, 3300, [('TargetArray', by_ref(ROWS_T), var('RowList', ROWS_T, 2700, 3450))], impure=True)
chain(set_shown, set_txt0, clr_add2, opt02, ok02, sel02, pi0, av_clr, clr_rows, rl_clr)
L(b_q['then'], set_shown['execute'])
loop_r = foreach(STR, 3100, 3300)
L(rl_clr['then'], loop_r['Exec'])
L(var('Queue', STRS, 2900, 3450), loop_r['Array'])
lk2 = loc_key(loop_r['Array Element'], 3400, 3400)
L(loop_r['LoopBody'], lk2['execute'])
cw_r = (Node(g, 'K2Node_CreateWidget', {}, 3700, 3400, module='UMGEditor')
        .pin('execute', EXEC).pin('then', EXEC, output=True)
        .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/UMG.UserWidget'"}, default_object=ROW)
        .pin('OwningPlayer', obj('/Script/Engine.PlayerController'))
        .pin('ReturnValue', ROW_T, output=True))
L(pure(GS, 'GetPlayerController', 3500, 3600, [('WorldContextObject', OBJ, self_pin(3350, 3650)), ('PlayerIndex', INT, '0')], obj('/Script/Engine.PlayerController')), cw_r['OwningPlayer'])
L(lk2['then'], cw_r['execute'])
row = cw_r['ReturnValue']
def row_part(row_pin, name, t, x, y):
    n = g.get_member_var(ROW_CLS, name, obj(t), ROW_T, x, y)
    L(row_pin, n['self'])
    return n[name]
num = pure(STRLIB, 'Conv_IntToString', 3800, 3800, [('inInt', INT, pure(KML, 'Add_IntInt', 3650, 3800, [('A', INT, loop_r['Array Index']), ('B', INT, '1')], INT))], STR)
rtxt = g.member_call(TEXTBLOCK, 'SetText', 4000, 3400, inputs=[('InText', TEXT)])
L(row_part(row, 'NameText', TEXTBLOCK, 3850, 3550), rtxt['self'])
L(pure(cls('/Script/Engine.KismetTextLibrary'), 'Conv_StringToText', 4000, 3700, [('InString', STR, concat([num, '. ', word(lk2['ReturnValue'], 3900, 3900)], 4000, 3850))], TEXT), rtxt['InText'])
addc = g.member_call('/Script/UMG.PanelWidget', 'AddChild', 4300, 3400, inputs=[('Content', obj('/Script/UMG.Widget'))], outputs=[('ReturnValue', obj('/Script/UMG.PanelSlot'))])
L(panel_part('Rows', VBOX, 4150, 3550), addc['self']); L(row, addc['Content'])
rl_add = arr('Array_Add', 4600, 3400, [('TargetArray', by_ref(ROWS_T), var('RowList', ROWS_T, 4450, 3550)), ('NewItem', by_ref(ROW_T), row)], INT, impure=True)
on_up = custom_event('OnUp', 0, 5800)
on_dn = custom_event('OnDown', 0, 6600)
on_del = custom_event('OnDelete', 0, 7400)
binds = []
for i, (btn, ev) in enumerate([('UpBtn', on_up), ('DownBtn', on_dn), ('DelBtn', on_del)]):
    bd = arco_clicked(4900 + 250 * i, 3400)
    rb = g.get_member_var(ROW_CLS, btn, ARCO_BTN_T, ROW_T, 4750 + 250 * i, 3600); L(row, rb['self'])
    L(rb[btn], bd['self']); L(ev['OutputDelegate'], bd['Delegate'])
    binds.append(bd)
rvis = g.member_call('/Script/UMG.Widget', 'SetVisibility', 4150, 3250, inputs=[('InVisibility', VIS, 'Visible')])
L(row, rvis['self'])   # rows must be hit-testable to start a drag
chain(cw_r, rtxt, rvis, addc, rl_add, *binds)
empty = pure(KML, 'SelectString', 2400, 3200, [('A', STR, 'Research queue v1.0: empty'), ('B', STR, 'Research queue v1.0'),
            ('bPickA', BOOL, pure(KML, 'EqualEqual_IntInt', 2300, 3250, [('A', INT, arr('Array_Length', 2150, 3250, [('TargetArray', by_ref(STRS), var('Queue', STRS, 2000, 3250))], INT)['ReturnValue']), ('B', INT, '0')], BOOL))], STR)
settext = g.member_call(TEXTBLOCK, 'SetText', 3400, 3150, inputs=[('InText', TEXT)])
L(panel_part('QueueText', TEXTBLOCK, 3200, 3050), settext['self'])
L(pure(cls('/Script/Engine.KismetTextLibrary'), 'Conv_StringToText', 3250, 3250, [('InString', STR, empty)], TEXT), settext['InText'])
L(loop_r['Completed'], settext['execute'])

# ---- 4) show the panel only while the research (tech tree) screen is open; checked every 15 ticks
beat_next = pure(KML, 'Percent_IntInt', 300, 4300, [('A', INT, pure(KML, 'Add_IntInt', 150, 4300, [('A', INT, var('Beat', INT, 0, 4300)), ('B', INT, '1')], INT)), ('B', INT, '15')], INT)
set_beat = setv('Beat', INT, 400, 4150, beat_next)
L(tseq['then_4'], set_beat['execute'])
b_beat = branch(set_beat['then'], AND(pure(KML, 'EqualEqual_IntInt', 600, 4300, [('A', INT, var('Beat', INT, 450, 4350)), ('B', INT, '0')], BOOL),
                                       pure(KSL, 'IsValid', 600, 4400, [('Object', OBJ, panel(450, 4450))], BOOL), 800, 4350), 800, 4150)

# mount the panel inside the game's own HUD (BP_PlayHud.MainHudCanvas), retried until it works
b_mnt = branch(None, AND(pure(KML, 'Not_PreBool', 600, 3900, [('A', BOOL, var('Mounted', BOOL, 450, 3900))], BOOL),
                          pure(KSL, 'IsValid', 600, 4000, [('Object', OBJ, panel(450, 4050))], BOOL), 800, 3950), 800, 3800)
pc_m = pure(GS, 'GetPlayerController', 900, 4000, [('WorldContextObject', OBJ, self_pin(750, 4050)), ('PlayerIndex', INT, '0')], obj('/Script/Engine.PlayerController'))
c_pc = g.obj_cast(PCP, 1050, 3800); L(pc_m, c_pc['Object']); L(b_mnt['then'], c_pc['execute'])
ph = g.get_member_var(cls(PCP), 'm_playHud', obj('/Script/ProjectArco.PlayHud'), obj(PCP), 1300, 4000)
L(c_pc['AsPlayerController_Play'], ph['self'])
c_hud = (Node(g, 'K2Node_DynamicCast', {'TargetType': PLAYHUD_CLS}, 1500, 3800)
         .pin('execute', EXEC).pin('then', EXEC, output=True).pin('CastFailed', EXEC, output=True)
         .pin('Object', obj('/Script/CoreUObject.Object')).pin('AsBP Play Hud', PLAYHUD_T, output=True).pin('bSuccess', BOOL, output=True))
L(ph['m_playHud'], c_hud['Object']); L(c_pc['then'], c_hud['execute'])
cnv = g.get_member_var(PLAYHUD_CLS, 'MainHudCanvas', obj('/Script/UMG.CanvasPanel'), PLAYHUD_T, 1750, 4000)
L(c_hud['AsBP Play Hud'], cnv['self'])
b_cnv = branch(c_hud['then'], pure(KSL, 'IsValid', 1900, 4050, [('Object', OBJ, cnv['MainHudCanvas'])], BOOL), 2000, 3800)
addc_h = g.member_call('/Script/UMG.CanvasPanel', 'AddChildToCanvas', 2250, 3800, inputs=[('Content', obj('/Script/UMG.Widget'))], outputs=[('ReturnValue', obj('/Script/UMG.CanvasPanelSlot'))])
L(cnv['MainHudCanvas'], addc_h['self']); L(panel(2100, 3950), addc_h['Content'])  # v14: HUD canvas draws under the research screen, so this path is unused
sl = addc_h['ReturnValue']
s_auto = g.member_call('/Script/UMG.CanvasPanelSlot', 'SetSize', 2550, 3800, inputs=[('InSize', V2D)]); L(sl, s_auto['self'])
L(pure(KML, 'MakeVector2D', 2450, 3950, [('X', DBL, '440.0'), ('Y', DBL, '760.0')], V2D), s_auto['InSize'])  # root is a Canvas Panel: give it a fixed box
s_pos = g.member_call('/Script/UMG.CanvasPanelSlot', 'SetPosition', 2800, 3800, inputs=[('InPosition', V2D)]); L(sl, s_pos['self'])
L(pure(KML, 'MakeVector2D', 2650, 3950, [('X', DBL, '20.0'), ('Y', DBL, '150.0')], V2D), s_pos['InPosition'])
s_z = g.member_call('/Script/UMG.CanvasPanelSlot', 'SetZOrder', 3050, 3800, inputs=[('InZOrder', INT, '0')]); L(sl, s_z['self'])
mnt1 = setv('Mounted', BOOL, 3300, 3800, 'true')
l_m = log(concat(['[ResearchQueue] panel mounted in game HUD'], 3550, 3950), 3550, 3800)
chain(addc_h, s_auto, s_pos, s_z, mnt1, l_m)
# no HUD found: fall back to the viewport so the panel still works
vp = g.member_call(UW, 'AddToViewport', 2250, 4050, inputs=[('ZOrder', INT, '5')]); L(panel(2100, 4150), vp['self'])
mnt2 = setv('Mounted', BOOL, 2500, 4050, 'true')
l_vp = log(concat(['[ResearchQueue] panel added to viewport'], 2750, 4200), 2750, 4050)
L(c_pc['CastFailed'], vp['execute']); L(c_hud['CastFailed'], vp['execute']); L(b_cnv['else'], vp['execute']); L(b_cnv['then'], vp['execute'])
chain(vp, mnt2, l_vp)
tn0 = setv('TreeNow', BOOL, 1050, 4150, 'false')
seq_b = sequence(2, 950, 4150)
L(b_beat['then'], seq_b['execute']); L(seq_b['then_0'], b_mnt['execute']); L(seq_b['then_1'], tn0['execute'])
views = tech_widgets(1300, 4150, wcls=TTV)
L(tn0['then'], views['execute'])
loop_v = foreach(obj(TTV), 1600, 4150)
L(views['then'], loop_v['Exec']); L(views['FoundWidgets'], loop_v['Array'])
def wpure(fn, target, out_t, x, y):
    n = g.member_call(WID, fn, x, y, pure=True, outputs=[('ReturnValue', out_t)])
    L(target, n['self'])
    return n['ReturnValue']
ve = loop_v['Array Element']
par = wpure('GetParent', ve, obj('/Script/UMG.PanelWidget'), 1700, 4500)
attached = pure(KML, 'BooleanOR', 2000, 4450, [('A', BOOL, wpure('IsInViewport', ve, BOOL, 1700, 4400)),
                                               ('B', BOOL, pure(KSL, 'IsValid', 1900, 4550, [('Object', OBJ, par)], BOOL))], BOOL)
open_v = AND(wpure('IsVisible', ve, BOOL, 1900, 4350), attached, 2150, 4400)
b_open = branch(loop_v['LoopBody'], open_v, 2000, 4150)
tn1 = setv('TreeNow', BOOL, 2250, 4150, 'true')
L(b_open['then'], tn1['execute'])
b_flip = branch(loop_v['Completed'], pure(KML, 'NotEqual_BoolBool', 1900, 4700, [('A', BOOL, var('TreeNow', BOOL, 1700, 4700)), ('B', BOOL, var('OnTree', BOOL, 1700, 4750))], BOOL), 2100, 4650)
set_ot = setv('OnTree', BOOL, 2350, 4650, var('TreeNow', BOOL, 2200, 4800))
L(b_flip['then'], set_ot['execute'])
b_vis = branch(set_ot['then'], var('OnTree', BOOL, 2450, 4850), 2600, 4650)
show_p = g.member_call(WID, 'SetVisibility', 2850, 4550, inputs=[('InVisibility', VIS, 'SelfHitTestInvisible')])
hide_p = g.member_call(WID, 'SetVisibility', 2850, 4800, inputs=[('InVisibility', VIS, 'Collapsed')])
L(panel(2700, 4500), show_p['self']); L(panel(2700, 4950), hide_p['self'])
L(b_vis['then'], show_p['execute']); L(b_vis['else'], hide_p['execute'])
l_open = log(concat(['[ResearchQueue] research screen ', pure(KML, 'SelectString', 3100, 4800, [('A', STR, 'open'), ('B', STR, 'closed'), ('bPickA', BOOL, var('OnTree', BOOL, 2950, 4900))], STR)], 3300, 4800), 3200, 4650)
L(show_p['then'], l_open['execute']); L(hide_p['then'], l_open['execute'])

# ================================================================ OnAdd / OnRemove (combo picks by the player)
def user_pick(ev, part, x, y):
    """Branch on: SelectionType != Direct(3) and SelectedIndex > 0. Returns (branch, index pin)."""
    idx = g.member_call(COMBO, 'GetSelectedIndex', x, y + 250, pure=True, outputs=[('ReturnValue', INT)])
    L(panel_part(part, COMBO, x - 200, y + 300), idx['self'])
    cond = AND(pure(KML, 'NotEqual_ByteByte', x, y + 150, [('A', {'PinCategory': 'byte'}, ev['SelectionType']), ('B', {'PinCategory': 'byte'}, '3')], BOOL),
               pure(KML, 'Greater_IntInt', x + 200, y + 250, [('A', INT, idx['ReturnValue']), ('B', INT, '0')], BOOL), x + 400, y + 150)
    return branch(ev['then'], cond, x + 600, y), idx['ReturnValue']

lp_pk = foreach(PICK_T, 200, 5000, brk=True)
L(on_pick['then'], lp_pk['Exec']); L(var('PickList', PICKS_T, 0, 5150), lp_pk['Array'])
hv_pk = g.member_call('/Script/UMG.Widget', 'IsHovered', 450, 5300, pure=True, outputs=[('ReturnValue', BOOL)])
pkb = g.get_member_var(PICK_CLS, 'PickBtn', ARCO_BTN_T, PICK_T, 300, 5350); L(lp_pk['Array Element'], pkb['self']); L(pkb['PickBtn'], hv_pk['self'])
b_pa = branch(lp_pk['LoopBody'], hv_pk['ReturnValue'], 650, 5000)
ia = lp_pk['Array Index']
key_a = Node(g, 'K2Node_GetArrayItem', {}, 900, 5300).pin('Array', by_ref(STRS)).pin('Dimension 1', INT).pin('Output', STR, output=True)
L(var('OptKeys', STRS, 700, 5300), key_a['Array']); L(ia, key_a['Dimension 1'])
in_q = arr('Array_Contains', 1100, 5250, [('TargetArray', by_ref(STRS), var('Queue', STRS, 900, 5200)), ('ItemToFind', by_ref(STR), key_a['Output'])], BOOL)
b_ok = branch(b_pa['then'], pure(KML, 'Not_PreBool', 1300, 5250, [('A', BOOL, in_q['ReturnValue'])], BOOL), 1100, 5000)
add_q = arr('Array_Add', 1350, 5000, [('TargetArray', by_ref(STRS), var('Queue', STRS, 1150, 5150)), ('NewItem', by_ref(STR), key_a['Output'])], INT, impure=True)
L(b_ok['then'], add_q['execute'])
sv2 = save_queue(1700, 5000)
l_add = log(concat(['[ResearchQueue] queued ', key_a['Output']], 2100, 5150), 2050, 5000)
chain(add_q, sv2, l_add)
L(l_add['then'], lp_pk['Break']); L(b_ok['else'], lp_pk['Break'])

# "+" button: show / hide the picker list
pk_t = g.get_member_var(WBP_CLS, 'PickBox', obj('/Script/UMG.Widget'), WBP_T, 200, 4850); L(panel(50, 4850), pk_t['self'])
set_po = setv('PickOpen', BOOL, 250, 4700, pure(KML, 'Not_PreBool', 150, 4800, [('A', BOOL, var('PickOpen', BOOL, 0, 4800))], BOOL))
L(on_tog['then'], set_po['execute'])
b_po = branch(set_po['then'], var('PickOpen', BOOL, 400, 4800), 500, 4700)
po_show = g.member_call(WID, 'SetVisibility', 750, 4650, inputs=[('InVisibility', VIS, 'Visible')])
po_hide = g.member_call(WID, 'SetVisibility', 750, 4800, inputs=[('InVisibility', VIS, 'Collapsed')])
L(pk_t['PickBox'], po_show['self']); L(pk_t['PickBox'], po_hide['self'])
L(b_po['then'], po_show['execute']); L(b_po['else'], po_hide['execute'])

# Up / Down / Delete: find the row whose button is hovered (the one just clicked)
def row_click(ev, btn, x, y, act):
    lp = foreach(ROW_T, x + 200, y, brk=True)
    L(ev['then'], lp['Exec'])
    L(var('RowList', ROWS_T, x, y + 150), lp['Array'])
    hv = g.member_call('/Script/UMG.Widget', 'IsHovered', x + 300, y + 300, pure=True, outputs=[('ReturnValue', BOOL)])
    rb = g.get_member_var(ROW_CLS, btn, ARCO_BTN_T, ROW_T, x + 150, y + 350); L(lp['Array Element'], rb['self'])
    L(rb[btn], hv['self'])
    bh = branch(lp['LoopBody'], hv['ReturnValue'], x + 550, y)
    first, last = act(lp['Array Index'], x + 800, y)
    L(bh['then'], first['execute'])
    sv = save_queue(x + 1900, y)
    L(last['then'], sv['execute'])
    lg = log(concat([f'[ResearchQueue] {btn} row ', pure(STRLIB, 'Conv_IntToString', x + 2200, y + 200, [('inInt', INT, lp['Array Index'])], STR)], x + 2400, y + 200), x + 2400, y)
    L(sv['then'], lg['execute'])
    rp = setv('Pushed', STR, x + 2700, y, '')
    L(lg['then'], rp['execute']); L(rp['then'], lp['Break'])
    return first

def act_swap(delta):
    def act(idx, x, y):
        other = pure(KML, 'Add_IntInt', x, y + 300, [('A', INT, idx), ('B', INT, str(delta))], INT)
        nq = arr('Array_Length', x, y + 400, [('TargetArray', by_ref(STRS), var('Queue', STRS, x - 200, y + 400))], INT)
        inside = AND(pure(KML, 'GreaterEqual_IntInt', x + 200, y + 300, [('A', INT, other), ('B', INT, '0')], BOOL),
                     pure(KML, 'Less_IntInt', x + 200, y + 400, [('A', INT, other), ('B', INT, nq['ReturnValue'])], BOOL), x + 400, y + 350)
        bi = branch(None, inside, x, y)
        sw = arr('Array_Swap', x + 300, y, [('TargetArray', by_ref(STRS), var('Queue', STRS, x + 150, y + 150)), ('FirstIndex', INT, idx), ('SecondIndex', INT, other)], impure=True)
        L(bi['then'], sw['execute'])
        return bi, sw
    return act
def act_del(idx, x, y):
    rm = arr('Array_Remove', x, y, [('TargetArray', by_ref(STRS), var('Queue', STRS, x - 200, y + 150)), ('IndexToRemove', INT, idx)], impure=True)
    return rm, rm
row_click(on_up, 'UpBtn', 200, 5800, act_swap(-1))
row_click(on_dn, 'DownBtn', 200, 6600, act_swap(1))
row_click(on_del, 'DelBtn', 200, 7400, act_del)


# ================================================================ MoveRow (called by WBP_QueueRow.OnDrop: drag From row onto To row)
on_mv = custom_event('MoveRow', 0, 8400, params=[('From', OBJ), ('To', OBJ)])
fi0 = setv('FromIdx', INT, 250, 8400, '-1'); ti0 = setv('ToIdx', INT, 500, 8400, '-1')
L(on_mv['then'], fi0['execute']); L(fi0['then'], ti0['execute'])
lp_m = foreach(ROW_T, 750, 8400)
L(ti0['then'], lp_m['Exec']); L(var('RowList', ROWS_T, 550, 8550), lp_m['Array'])
sq_m = sequence(2, 1000, 8400)
L(lp_m['LoopBody'], sq_m['execute'])
eq_f = pure(KML, 'EqualEqual_ObjectObject', 1000, 8650, [('A', OBJ, lp_m['Array Element']), ('B', OBJ, on_mv['From'])], BOOL)
eq_t = pure(KML, 'EqualEqual_ObjectObject', 1000, 8750, [('A', OBJ, lp_m['Array Element']), ('B', OBJ, on_mv['To'])], BOOL)
b_f = branch(sq_m['then_0'], eq_f, 1250, 8400)
b_t = branch(sq_m['then_1'], eq_t, 1250, 8550)
L(b_f['then'], setv('FromIdx', INT, 1500, 8400, lp_m['Array Index'])['execute'])
L(b_t['then'], setv('ToIdx', INT, 1500, 8550, lp_m['Array Index'])['execute'])
fi = var('FromIdx', INT, 1000, 9000); ti = var('ToIdx', INT, 1000, 9100)
ok_m = AND(AND(pure(KML, 'GreaterEqual_IntInt', 1200, 8950, [('A', INT, fi), ('B', INT, '0')], BOOL),
               pure(KML, 'GreaterEqual_IntInt', 1200, 9050, [('A', INT, ti), ('B', INT, '0')], BOOL), 1400, 9000),
           pure(KML, 'NotEqual_IntInt', 1200, 9150, [('A', INT, fi), ('B', INT, ti)], BOOL), 1550, 9050)
b_m = branch(lp_m['Completed'], ok_m, 1700, 8850)
mk_item = Node(g, 'K2Node_GetArrayItem', {}, 1750, 9100).pin('Array', by_ref(STRS)).pin('Dimension 1', INT).pin('Output', STR, output=True)
L(var('Queue', STRS, 1600, 9200), mk_item['Array']); L(var('FromIdx', INT, 1600, 9250), mk_item['Dimension 1'])
set_mk = setv('MoveKey', STR, 1950, 8850, mk_item['Output'])
rm_m = arr('Array_Remove', 2200, 8850, [('TargetArray', by_ref(STRS), var('Queue', STRS, 2050, 9000)), ('IndexToRemove', INT, var('FromIdx', INT, 2050, 9050))], impure=True)
ins_m = arr('Array_Insert', 2450, 8850, [('TargetArray', by_ref(STRS), var('Queue', STRS, 2300, 9000)), ('NewItem', by_ref(STR), var('MoveKey', STR, 2300, 9050)), ('Index', INT, var('ToIdx', INT, 2300, 9100))], impure=True)
sv_m = save_queue(2900, 8850)
pu_m = setv('Pushed', STR, 3300, 8850, '')
l_m = log(concat(['[ResearchQueue] dragged ', var('MoveKey', STR, 3400, 9000), ' to #', pure(STRLIB, 'Conv_IntToString', 3500, 9050, [('inInt', INT, pure(KML, 'Add_IntInt', 3400, 9100, [('A', INT, var('ToIdx', INT, 3300, 9100)), ('B', INT, '1')], INT))], STR)], 3600, 9000), 3600, 8850)
chain(b_m, set_mk, rm_m, ins_m, sv_m, pu_m, l_m) if False else None
L(b_m['then'], set_mk['execute']); chain(set_mk, rm_m, ins_m, sv_m, pu_m, l_m)

# ---------------------------------------------------------------- write
text = g.text()
for n in g.nodes:
    if getattr(n, 'user_pins', None):
        marker = f'Begin Object Class=/Script/BlueprintGraph.K2Node_CustomEvent Name="{n.name}"'
        extra = ''.join(
            f'   CustomProperties UserDefinedPin (PinName="{pn}",PinType=(' + ','.join(f'{k}="{t[k]}"' for k in t) + '),DesiredPinDirection=EGPD_Output)\n'
            for pn, t in n.user_pins)
        text = text.replace(marker + '\n', marker + '\n' + extra, 1)
path = sys.argv[1] if len(sys.argv) > 1 else 'BP_MapLoad.txt'
open(path, 'w', newline='\r\n').write(text)
print('wrote', path, len(g.nodes), 'nodes')
