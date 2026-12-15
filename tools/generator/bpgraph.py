"""Tiny builder for Unreal Blueprint node copy-paste text (what Ctrl+C in a graph produces).

Build nodes and connect pins in Python, then paste the text into a Blueprint graph with Ctrl+V.
Format follows UE 5.6 UEdGraphPin::ExportTextItem: (PinId=..,PinName="..",Direction="..",
PinType.*=..,DefaultValue="..",LinkedTo=(NodeName PinId,),). On paste the editor reconstructs each
node's pins and restores links/defaults by pin name, so only the pins we use need listing.
"""
import uuid

EXEC = {'PinCategory': 'exec'}
BOOL = {'PinCategory': 'bool'}
STR = {'PinCategory': 'string'}
INT = {'PinCategory': 'int'}
FLOAT = {'PinCategory': 'real', 'PinSubCategory': 'float'}
OBJECT = {'PinCategory': 'object', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/CoreUObject.Object'"}
SELF = {'PinCategory': 'object', 'PinSubCategory': 'self'}


DOUBLE = {'PinCategory': 'real', 'PinSubCategory': 'double'}
TEXT = {'PinCategory': 'text'}


def obj(class_path):
    """Object reference pin, e.g. obj('/Script/Engine.Actor')."""
    return {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/CoreUObject.Class'{class_path}'"}


def bp_obj(class_path):
    """Object reference to a Blueprint class, e.g. bp_obj('/Game/X/W_Foo.W_Foo_C')."""
    return {'PinCategory': 'object', 'PinSubCategoryObject': f"/Script/Engine.WidgetBlueprintGeneratedClass'{class_path}'"}


def class_of(class_path):
    """Class reference pin (TSubclassOf)."""
    return {'PinCategory': 'class', 'PinSubCategoryObject': f"/Script/CoreUObject.Class'{class_path}'"}


def struct(struct_path):
    return {'PinCategory': 'struct', 'PinSubCategoryObject': f"/Script/CoreUObject.ScriptStruct'{struct_path}'"}


def enum(enum_path):
    return {'PinCategory': 'byte', 'PinSubCategoryObject': f"/Script/CoreUObject.Enum'{enum_path}'"}


def map_of(key, value):
    term = f'(TerminalCategory="{value["PinCategory"]}"' + \
           (f',TerminalSubCategory="{value["PinSubCategory"]}"' if value.get('PinSubCategory') else '') + \
           (f',TerminalSubCategoryObject="{value["PinSubCategoryObject"]}"' if value.get('PinSubCategoryObject') else '') + ')'
    return {**key, 'ContainerType': 'Map', 'PinValueType': term}


def array_of(t):
    return {**t, 'ContainerType': 'Array'}


def by_ref(t):
    return {**t, 'bIsReference': 'True'}


def cls(path):
    """Object path for a native class, e.g. /Script/Engine.Actor."""
    return f"/Script/CoreUObject.Class'{path}'"


def bp_class(path):
    """Object path for a Blueprint class, e.g. /Game/Mods/X/BFL_Foo.BFL_Foo_C."""
    return f"/Script/Engine.BlueprintGeneratedClass'{path}'"


def guid():
    return uuid.uuid4().hex.upper()


class Pin:
    def __init__(self, node, name, ptype, output, default=None, default_object=None):
        self.node, self.name, self.type, self.output, self.default = node, name, ptype, output, default
        self.default_object = default_object
        self.id = guid()
        self.links = []

    def text(self):
        parts = [f'PinId={self.id}', f'PinName="{self.name}"']
        if self.output:
            parts.append('Direction="EGPD_Output"')
        for k, v in self.type.items():
            quoted = v if v in ('True', 'False', 'Array', 'Map', 'Set') or v.startswith('(') else f'"{v}"'
            parts.append(f'PinType.{k}={quoted}')
        if self.default is not None:
            parts.append(f'DefaultValue="{self.default}"')
        if self.default_object is not None:
            parts.append(f'DefaultObject="{self.default_object}"')
        if self.links:
            parts.append('LinkedTo=(' + ''.join(f'{p.node.name} {p.id},' for p in self.links) + ')')
        return '(' + ','.join(parts) + ',)'


class Node:
    def __init__(self, graph, cls_name, props, x, y, module='BlueprintGraph'):
        self.cls = cls_name
        self.module = module
        self.name = graph.next_name(cls_name)
        self.props, self.x, self.y = props, x, y
        self.pins = {}
        graph.nodes.append(self)

    def pin(self, name, ptype, output=False, default=None, default_object=None):
        self.pins[name] = Pin(self, name, ptype, output, default, default_object)
        return self

    def __getitem__(self, name):
        return self.pins[name]

    def text(self):
        lines = [f'Begin Object Class=/Script/{self.module}.{self.cls} Name="{self.name}"']
        lines += [f'   {k}={v}' for k, v in self.props.items()]
        lines += [f'   NodePosX={self.x}', f'   NodePosY={self.y}', f'   NodeGuid={guid()}']
        lines += [f'   CustomProperties Pin {p.text()}' for p in self.pins.values()]
        lines.append('End Object')
        return '\n'.join(lines)


class Graph:
    def __init__(self):
        self.nodes = []
        self.counts = {}

    def next_name(self, cls_name):
        n = self.counts.get(cls_name, 0)
        self.counts[cls_name] = n + 1
        return f'{cls_name}_{n}'

    @staticmethod
    def link(a, b):
        a.links.append(b)
        b.links.append(a)

    # --- node helpers -------------------------------------------------------------------------
    def event(self, parent, member, x, y, outputs=()):
        n = Node(self, 'K2Node_Event',
                 {'EventReference': f'(MemberParent="{parent}",MemberName="{member}")', 'bOverrideFunction': 'True'}, x, y)
        n.pin('then', EXEC, output=True)
        for name, t in outputs:
            n.pin(name, t, output=True)
        return n

    def call(self, parent, member, x, y, inputs=(), outputs=(), pure=False):
        # Array library functions need K2Node_CallArrayFunction: plain K2Node_CallFunction resolves
        # Set/Map wildcards (ConformContainerPins) but not ArrayParm ones.
        kind = 'K2Node_CallArrayFunction' if 'KismetArrayLibrary' in parent else 'K2Node_CallFunction'
        n = Node(self, kind, {'FunctionReference': f'(MemberParent="{parent}",MemberName="{member}")'}, x, y)
        if not pure:
            n.pin('execute', EXEC).pin('then', EXEC, output=True)
        for spec in inputs:
            name, t, default = (list(spec) + [None])[:3]
            n.pin(name, t, default=default)
        for name, t in outputs:
            n.pin(name, t, output=True)
        return n

    def branch(self, x, y):
        return (Node(self, 'K2Node_IfThenElse', {}, x, y)
                .pin('execute', EXEC).pin('Condition', BOOL, default='true')
                .pin('then', EXEC, output=True).pin('else', EXEC, output=True))

    def get_var(self, name, t, x, y):
        return Node(self, 'K2Node_VariableGet', {'VariableReference': f'(MemberName="{name}",bSelfContext=True)'}, x, y) \
            .pin(name, t, output=True)

    def set_var(self, name, t, x, y, default=None):
        return (Node(self, 'K2Node_VariableSet', {'VariableReference': f'(MemberName="{name}",bSelfContext=True)'}, x, y)
                .pin('execute', EXEC).pin('then', EXEC, output=True)
                .pin(name, t, default=default).pin('Output_Get', t, output=True))

    def self_ref(self, x, y):
        return Node(self, 'K2Node_Self', {}, x, y).pin('self', SELF, output=True)

    def member_call(self, target_class_path, member, x, y, inputs=(), outputs=(), pure=False, target_type=None):
        """Call a member function; the target goes into the 'self' pin."""
        n = self.call(cls(target_class_path), member, x, y, inputs=inputs, outputs=outputs, pure=pure)
        n.pin('self', target_type or obj(target_class_path))
        return n

    def get_member_var(self, owner_class, name, t, owner_type, x, y):
        """Read a variable of another object (target goes into 'self')."""
        return (Node(self, 'K2Node_VariableGet',
                     {'VariableReference': f'(MemberParent="{owner_class}",MemberName="{name}")', 'SelfContextInfo': 'NotSelfContext'}, x, y)
                .pin(name, t, output=True).pin('self', owner_type))

    def array_get(self, t, x, y):
        """K2Node_GetArrayItem ('GET' node): Array, Dimension 1 -> Output."""
        return (Node(self, 'K2Node_GetArrayItem', {}, x, y)
                .pin('Array', array_of(t)).pin('Dimension 1', INT, default='0').pin('Output', t, output=True))

    def class_cast(self, target_class_path, x, y):
        name = target_class_path.rsplit('.', 1)[1]
        return (Node(self, 'K2Node_ClassDynamicCast', {'TargetType': f"/Script/CoreUObject.Class'{target_class_path}'"}, x, y)
                .pin('execute', EXEC).pin('then', EXEC, output=True).pin('CastFailed', EXEC, output=True)
                .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/CoreUObject.Object'"})
                .pin(f'As{name}', class_of(target_class_path), output=True).pin('bSuccess', BOOL, output=True))

    def obj_cast(self, target_class_path, x, y):
        """K2Node_DynamicCast (impure): Object -> As<Class>. The output pin is matched by its 'As' prefix."""
        name = target_class_path.rsplit('.', 1)[1]
        return (Node(self, 'K2Node_DynamicCast', {'TargetType': f"/Script/CoreUObject.Class'{target_class_path}'"}, x, y)
                .pin('execute', EXEC).pin('then', EXEC, output=True).pin('CastFailed', EXEC, output=True)
                .pin('Object', obj('/Script/CoreUObject.Object'))
                .pin(f'As{name}', obj(target_class_path), output=True).pin('bSuccess', BOOL, output=True))

    def create_widget(self, widget_class_path, x, y):
        return (Node(self, 'K2Node_CreateWidget', {}, x, y, module='UMGEditor')
                .pin('execute', EXEC).pin('then', EXEC, output=True)
                .pin('Class', {'PinCategory': 'class', 'PinSubCategoryObject': "/Script/CoreUObject.Class'/Script/UMG.UserWidget'"},
                     default_object=widget_class_path)
                .pin('OwningPlayer', obj('/Script/Engine.PlayerController'))
                .pin('ReturnValue', bp_obj(widget_class_path), output=True))

    def make_array(self, t, values, x, y):
        n = Node(self, 'K2Node_MakeArray', {'NumInputs': str(len(values))}, x, y)
        n.pin('Array', array_of(t), output=True)
        for i, v in enumerate(values):
            n.pin(f'[{i}]', t, default=v)
        return n

    def text(self):
        return '\n'.join(n.text() for n in self.nodes) + '\n'
