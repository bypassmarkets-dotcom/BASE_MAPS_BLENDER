"""Tiny helpers for building node trees from Python."""
import bpy


class NB:
    def __init__(self, tree):
        self.t = tree
        self.n = tree.nodes
        self.l = tree.links
        self._x = 0

    def node(self, kind, **props):
        nd = self.n.new(kind)
        for k, v in props.items():
            setattr(nd, k, v)
        nd.location = (self._x, 0)
        self._x += 200
        return nd

    def link(self, a, b):
        self.l.new(a, b)

    def set(self, sock, val):
        if isinstance(val, bpy.types.NodeSocket):
            self.link(val, sock)
        else:
            sock.default_value = val

    def math(self, op, a, b=None, c=None, tree_kind="ShaderNodeMath"):
        nd = self.node(tree_kind, operation=op)
        self.set(nd.inputs[0], a)
        if b is not None:
            self.set(nd.inputs[1], b)
        if c is not None:
            self.set(nd.inputs[2], c)
        return nd.outputs[0]

    def vmath(self, op, a, b=None):
        nd = self.node("ShaderNodeVectorMath", operation=op)
        self.set(nd.inputs[0], a)
        if b is not None:
            self.set(nd.inputs[1], b)
        return nd.outputs["Value"] if op in ("LENGTH", "DISTANCE", "DOT_PRODUCT") else nd.outputs["Vector"]

    def xyz(self, x=0.0, y=0.0, z=0.0):
        nd = self.node("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            self.set(nd.inputs[i], v)
        return nd.outputs[0]

    def sep(self, v):
        nd = self.node("ShaderNodeSeparateXYZ")
        self.set(nd.inputs[0], v)
        return nd.outputs


def new_gn(name):
    ng = bpy.data.node_groups.get(name)
    if ng:
        bpy.data.node_groups.remove(ng)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    return ng


def sock(ng, name, kind, io="INPUT", default=None, mn=None, mx=None):
    s = ng.interface.new_socket(name, in_out=io, socket_type=kind)
    if default is not None:
        s.default_value = default
    if mn is not None:
        s.min_value = mn
    if mx is not None:
        s.max_value = mx
    return s


def set_modifier_input(mod, name, value):
    for item in mod.node_group.interface.items_tree:
        if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == name:
            mod[item.identifier] = value
            return item.identifier
    raise KeyError(name)


def modifier_input_path(mod, name):
    for item in mod.node_group.interface.items_tree:
        if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == name:
            return f'modifiers["{mod.name}"]["{item.identifier}"]'
    raise KeyError(name)


def add_driver(id_block, path, ctrl, prop, expr="v", index=-1):
    fc = id_block.driver_add(path, index) if index >= 0 else id_block.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    var = d.variables.new()
    var.name = "v"
    var.type = "SINGLE_PROP"
    var.targets[0].id_type = "OBJECT"
    var.targets[0].id = ctrl
    var.targets[0].data_path = f'["{prop}"]'
    d.expression = expr
    return fc
