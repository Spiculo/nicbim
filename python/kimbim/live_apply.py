# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply live record changes to the open IFC model, instead of reloading the file.

The session's ordered state is a dict of canonical records. A remote operation carries
`kimbim-live-delta/1` changes: `{key, base, next}` per record. This module applies the rooted
records (`o/<GlobalId>`) and their shared nodes (`n/<id>`) to the app's open `ifcopenshell.file`
in place, reusing existing entities so a name, property or placement edit keeps the model's
identity, the camera and the undo stack.

Loose records (`l/`) are not applied here: the caller falls back to the reload path.
"""
from __future__ import annotations

import ifcopenshell

from . import records


class NeedsReload(Exception):
    """The change set touches something this applier does not handle; reload the IFC instead."""


class Applier:
    def __init__(self, model):
        self.model = model
        name = model.schema_identifier if model.schema_identifier in ("IFC4X3_ADD2",) else model.schema
        self.schema = records.Schema(name)
        self.roots: dict[str, ifcopenshell.entity_instance] = {}
        self.nodes: dict[str, ifcopenshell.entity_instance] = {}
        self.node_map: dict[str, ifcopenshell.entity_instance] | None = None
        self.created: list = []

    # ---------------------------------------------------------------- lookups

    def root(self, gid):
        entity = self.roots.get(gid)
        if entity is not None:
            return entity
        try:
            entity = self.model.by_guid(gid)
        except RuntimeError:
            raise NeedsReload(f"missing root {gid}") from None
        self.roots[gid] = entity
        return entity

    def _build_node_map(self):
        if self.node_map is not None:
            return
        _records, decomposer = records.decompose(self.model)
        self.node_map = {nid: self.model.by_id(eid) for eid, nid in decomposer.inst_node_key.items()}

    def node(self, nid):
        entity = self.nodes.get(nid)
        if entity is not None:
            return entity
        self._build_node_map()
        entity = self.node_map.get(nid)
        if entity is None:
            raise NeedsReload(f"missing shared node {nid}")
        self.nodes[nid] = entity
        return entity

    def anchor(self, path):
        gid, attr = path.split("/", 1)
        value = getattr(self.root(gid), attr)
        if value is None:
            raise NeedsReload(f"missing anchor {path}")
        return value

    # ---------------------------------------------------------------- values

    def _new_entity(self, *args, **kwargs):
        entity = self.model.create_entity(*args, **kwargs)
        self.created.append(entity)
        return entity

    def decode(self, value, param_type):
        if isinstance(value, dict):
            if "@o" in value:
                return self.root(value["@o"])
            if "@n" in value:
                return self.node(value["@n"])
            if "@a" in value:
                return self.anchor(value["@a"])
            if "@t" in value:
                decl = self.schema.s.declaration_by_name(value["@t"]).as_type_declaration()
                inner = self.decode(value["v"], decl.declared_type() if decl else None)
                return self._new_entity(value["@t"], inner)
            return self.make_entity(value)
        if isinstance(value, list):
            _kind, element_type = records.agg_info(param_type) if param_type is not None else (None, None)
            return [self.decode(item, element_type) for item in value]
        return value

    def make_entity(self, record):
        args = {}
        for name, _index, param_type in self.schema.attrs(record["t"]):
            if name in record["a"]:
                args[name] = self.decode(record["a"][name], param_type)
        return self._new_entity(record["t"], **args)

    def _discard(self, value):
        """Remove inline entities that the new value no longer references, if nothing else does."""
        if isinstance(value, (tuple, list)):
            for item in value:
                self._discard(item)
            return
        if not isinstance(value, ifcopenshell.entity_instance) or value.id() == 0:
            return
        try:
            if self.model.get_total_inverses(value) == 0:
                self.model.remove(value)
        except Exception:  # noqa: BLE001  (a shared or already removed entity is left alone)
            pass

    @staticmethod
    def _same(current, new):
        if current is new:
            return True
        if isinstance(new, (str, int, float, bool)) or new is None:
            return current == new
        return False

    def apply_value(self, current, base_value, value, param_type):
        if isinstance(value, dict):
            if "@o" in value:
                return self.root(value["@o"])
            if "@n" in value:
                return self.node(value["@n"])
            if "@a" in value:
                return self.anchor(value["@a"])
            if "@t" in value:
                decl = self.schema.s.declaration_by_name(value["@t"]).as_type_declaration()
                inner_type = decl.declared_type() if decl else None
                if isinstance(current, ifcopenshell.entity_instance) and current.id() == 0 \
                        and current.is_a() == value["@t"]:
                    inner_base = base_value.get("v") if isinstance(base_value, dict) else None
                    inner = self.apply_value(current.wrappedValue, inner_base, value["v"], inner_type)
                    if self._same(current.wrappedValue, inner):
                        return current
                    return self._new_entity(value["@t"], inner)
                return self.decode(value, param_type)
            if isinstance(current, ifcopenshell.entity_instance) and current.id() != 0 \
                    and current.is_a() == value["t"]:
                self.apply_entity(current, base_value if isinstance(base_value, dict) else None, value)
                return current
            return self.make_entity(value)
        if isinstance(value, list):
            _kind, element_type = records.agg_info(param_type) if param_type is not None else (None, None)
            if isinstance(current, (tuple, list)) and len(current) == len(value):
                base_items = base_value if isinstance(base_value, list) and len(base_value) == len(value) \
                    else [None] * len(value)
                items = [self.apply_value(old, base, new, element_type)
                         for old, base, new in zip(current, base_items, value)]
                if all(old is new for old, new in zip(current, items)):
                    return current
                return items
            return [self.decode(item, element_type) for item in value]
        return value

    def apply_entity(self, inst, base, record):
        for name, _index, param_type in self.schema.attrs(record["t"]):
            current = getattr(inst, name)
            in_next = name in record["a"]
            in_base = bool(base) and name in base.get("a", {})
            if in_next and in_base and record["a"][name] == base["a"][name]:
                continue  # unchanged: never touch a shared node or anchor we do not handle
            if in_next:
                new = self.apply_value(current, base["a"][name] if in_base else None,
                                       record["a"][name], param_type)
                if self._same(current, new):
                    continue
                setattr(inst, name, new)
                self._discard(current)
            elif in_base and current is not None \
                    and not (isinstance(current, (tuple, list)) and len(current) == 0):
                try:
                    setattr(inst, name, None)
                except Exception:  # noqa: BLE001  (a required attribute is never absent in a record)
                    pass

    # ---------------------------------------------------------------- changes

    def apply(self, changes) -> dict:
        before_roots = {entity.GlobalId for entity in self.model.by_type("IfcRoot")}
        root_changes: list[dict] = []
        node_changes: list[dict] = []
        removed_roots: list[str] = []
        removed_nodes: list[str] = []

        for change in changes:
            key = str(change.get("key") or "")
            nxt = change.get("next")
            if key.startswith("o/"):
                gid = key[2:]
                if nxt is None:
                    removed_roots.append(gid)
                    continue
                if not isinstance(nxt, dict) or "t" not in nxt:
                    raise NeedsReload(f"record {key} is malformed")
                root_changes.append({"gid": gid, "base": change.get("base"), "record": nxt})
            elif key.startswith("n/"):
                nid = key[2:]
                if nxt is None:
                    removed_nodes.append(nid)
                else:
                    if not isinstance(nxt, dict) or "t" not in nxt:
                        raise NeedsReload(f"record {key} is malformed")
                    node_changes.append({"nid": nid, "base": change.get("base"), "record": nxt})
            else:
                raise NeedsReload(f"record {key or '(empty)'} cannot be applied in place")

        # Shells for new shared nodes first, then their attributes (they can reference each other).
        for change in node_changes:
            if change["base"] is None:
                self.nodes[change["nid"]] = self._new_entity(change["record"]["t"])
        for change in node_changes:
            inst = self.nodes.get(change["nid"])
            if inst is None:
                self._build_node_map()
                inst = self.node_map.get(change["nid"])
                if inst is not None:
                    self.nodes[change["nid"]] = inst
            if inst is None:
                inst = self._new_entity(change["record"]["t"])
                self.nodes[change["nid"]] = inst
            self.apply_entity(inst, change["base"], change["record"])

        # Root shells first, so a new root can reference another new root.
        for change in root_changes:
            if change["base"] is None:
                self.roots[change["gid"]] = self._new_entity(change["record"]["t"])

        changed: list[str] = []
        for change in root_changes:
            gid = change["gid"]
            record = change["record"]
            inst = self.roots.get(gid)
            if inst is None:
                try:
                    inst = self.model.by_guid(gid)
                except RuntimeError:
                    inst = None
            if inst is not None and inst.is_a() != record["t"]:
                self._remove_root(inst)
                inst = None
            if inst is None:
                inst = self._new_entity(record["t"])
                self.roots[gid] = inst
            self.apply_entity(inst, change["base"], record)
            changed.append(gid)

        for gid in removed_roots:
            inst = self.roots.get(gid)
            if inst is None:
                try:
                    inst = self.model.by_guid(gid)
                except RuntimeError:
                    continue
            self._remove_root(inst)
            self.roots.pop(gid, None)

        for nid in removed_nodes:
            inst = self.nodes.get(nid)
            if inst is None:
                self._build_node_map()
                inst = self.node_map.get(nid)
            if inst is None:
                continue
            try:
                if self.model.get_total_inverses(inst) == 0:
                    self.model.remove(inst)
            except Exception:  # noqa: BLE001
                pass

        # A created inline entity that ended up unreferenced (a replaced representation, a node
        # superseded by an existing one) would become a loose record and diverge from the session.
        # Removing an unreferenced parent can orphan its children, so repeat until nothing goes.
        remaining = [entity for entity in self.created if entity.id() != 0 and not entity.is_a("IfcRoot")]
        while True:
            dropped = False
            for entity in list(remaining):
                try:
                    if self.model.get_total_inverses(entity) == 0:
                        self.model.remove(entity)
                        remaining.remove(entity)
                        dropped = True
                except Exception:  # noqa: BLE001  (already removed with a parent)
                    remaining.remove(entity)
            if not dropped:
                break

        after_roots = {entity.GlobalId for entity in self.model.by_type("IfcRoot")}
        removed = sorted(before_roots - after_roots)
        return {"changed": list(dict.fromkeys(changed)), "removed": removed}

    def _remove_root(self, inst):
        gid = getattr(inst, "GlobalId", "")

        def gone():
            if not gid:
                return False
            try:
                self.model.by_guid(gid)
                return False
            except RuntimeError:
                return True

        try:
            if inst.is_a("IfcProduct"):
                import ifcopenshell.api.root

                try:
                    ifcopenshell.api.root.remove_product(self.model, product=inst)
                except Exception:  # noqa: BLE001  (the delta may already have cut its relationships)
                    pass
                if not gone():
                    self.model.remove(inst)
            else:
                self.model.remove(inst)
        except Exception as exc:  # noqa: BLE001
            if not gone():
                raise NeedsReload(f"cannot remove {inst.is_a()} #{inst.id()}: {exc}") from None


def apply_changes(model, changes) -> dict:
    return Applier(model).apply(changes)
