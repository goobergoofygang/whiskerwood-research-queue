"""Paste snippets for WBP_QueueRow's three overrides: OnMouseButtonDown, OnDragDetected, OnDrop."""
import sys
from bpgraph import BOOL, EXEC, STR, INT, TEXT, Graph, Node, cls, obj, struct, by_ref
ROW = '/Game/Mods/ResearchQueue/WBP_QueueRow.WBP_QueueRow_C'
ROW_T = {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/UMG.WidgetBlueprintGeneratedClass'{ROW}'"}
MAP = '/Game/Mods/ResearchQueue/BP_MapLoad.BP_MapLoad_C'
MAP_T = {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/Engine.BlueprintGeneratedClass'{MAP}'"}
MAP_CLS = f"/Script/Engine.BlueprintGeneratedClass'{MAP}'"
WBL = cls('/Script/UMG.WidgetBlueprintLibrary')
GS = cls('/Script/Engine.GameplayStatics')
OBJ = obj('/Script/CoreUObject.Object')
TEXTBLOCK = '/Script/UMG.TextBlock'
DDO = '/Script/UMG.DragDropOperation'

def write(g, path):
    open(path, 'w', newline='\r\n').write(g.text()); print('wrote', path, len(g.nodes))

# A) OnMouseButtonDown: return DetectDragIfPressed(MouseEvent, self, LeftMouseButton)
g = Graph()
n = g.call(WBL, 'DetectDragIfPressed', 300, 0,
           inputs=[('PointerEvent', by_ref(struct('/Script/SlateCore.PointerEvent'))), ('WidgetDetectingDrag', obj('/Script/UMG.Widget')),
                   ('DragKey', struct('/Script/InputCore.Key'), '(KeyName="LeftMouseButton")')],
           outputs=[('ReturnValue', struct('/Script/UMG.EventReply'))])
g.link(g.self_ref(100, 150)['self'], n['WidgetDetectingDrag'])
write(g, 'Row_OnMouseButtonDown.txt')

# B) OnDragDetected: visual = new row showing our name; Operation = CreateDragDropOperation(Payload=self, visual)
g = Graph()
cw = (Node(g, 'K2Node_CreateWidget', {}, 0, 0, module='UMGEditor')
      .pin('execute', EXEC).pin('then', EXEC, output=True)
      .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/UMG.UserWidget'"}, default_object=ROW)
      .pin('OwningPlayer', obj('/Script/Engine.PlayerController'))
      .pin('ReturnValue', ROW_T, output=True))
nt = g.get_member_var(f"/Script/UMG.WidgetBlueprintGeneratedClass'{ROW}'", 'NameText', obj(TEXTBLOCK), ROW_T, 250, 200)
g.link(cw['ReturnValue'], nt['self'])
st = g.member_call(TEXTBLOCK, 'SetText', 400, 0, inputs=[('InText', TEXT)])
g.link(nt['NameText'], st['self'])
mine = g.get_var('NameText', obj(TEXTBLOCK), 150, 350)
gt = g.member_call(TEXTBLOCK, 'GetText', 300, 350, pure=True, outputs=[('ReturnValue', TEXT)])
g.link(mine['NameText'], gt['self']); g.link(gt['ReturnValue'], st['InText'])
op = (Node(g, 'K2Node_CreateDragDropOperation', {}, 700, 0, module='UMGEditor')
      .pin('execute', EXEC).pin('then', EXEC, output=True)
      .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': f"/Script/CoreUObject.Class'{DDO}'"}, default_object=DDO)
      .pin('Payload', OBJ).pin('DefaultDragVisual', obj('/Script/UMG.Widget'))
      .pin('ReturnValue', obj(DDO), output=True))
g.link(st['then'], op['execute']); g.link(cw['then'], st['execute'])
g.link(g.self_ref(550, 200)['self'], op['Payload'])
g.link(cw['ReturnValue'], op['DefaultDragVisual'])
write(g, 'Row_OnDragDetected.txt')

# C) OnDrop: GetActorOfClass(BP_MapLoad).MoveRow(From = Operation.Payload, To = self)
g = Graph()
ga = g.call(GS, 'GetActorOfClass', 0, 0, inputs=[('WorldContextObject', OBJ)], outputs=[('ReturnValue', MAP_T)])
ga.pin('ActorClass', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/Engine.Actor'"}, default_object=MAP)
g.link(g.self_ref(-150, 150)['self'], ga['WorldContextObject'])
pl = g.get_member_var(cls(DDO), 'Payload', OBJ, obj(DDO), 150, 250)
mv = Node(g, 'K2Node_CallFunction', {'FunctionReference': f'(MemberParent="{MAP_CLS}",MemberName="MoveRow")'}, 400, 0)
mv.pin('execute', EXEC).pin('then', EXEC, output=True).pin('self', MAP_T).pin('From', OBJ).pin('To', OBJ)
g.link(ga['then'], mv['execute']); g.link(ga['ReturnValue'], mv['self'])
g.link(pl['Payload'], mv['From']); g.link(g.self_ref(250, 350)['self'], mv['To'])
write(g, 'Row_OnDrop.txt')
