"""A fake ShotGrid for pipingHot's tests: just enough of shotgun_api3.Shotgun
(entities in dicts, filters 'is' / 'type_is', batch, add/remove modes,
schema lists), recording every write, so tests never touch the real site."""
import os


class FakeShotgun(object):
    """Just enough of shotgun_api3.Shotgun: entities in dicts, filters 'is',
    'type_is' and the project link; records every write."""

    def __init__(self):
        self.db, self.writes, self.next_id = {}, [], 1000
        self.made_fields = set()
        self.schema = {("Shot", "sg_status_list"): ["wtg", "ip", "fin"],
                       ("Sequence", "sg_sequence_type"): []}

    def add(self, _type, **data):
        self.next_id += 1
        data.update(type=_type, id=self.next_id)
        self.db.setdefault(_type, []).append(data)
        return data

    def _match(self, row, filters):
        for f in filters:
            if isinstance(f, dict):         # {"filter_operator": "any" / "all", "filters": [...]}
                parts = [self._match(row, [g]) for g in f["filters"]]
                if not (any(parts) if f["filter_operator"] in ("any", "or") else all(parts)):
                    return False
                continue
            field, op, value = f
            have = row.get(field)
            if op == "is":
                if isinstance(value, dict):
                    if not (isinstance(have, dict) and have.get("id") == value.get("id")):
                        return False
                elif have != value:
                    return False
            elif op == "type_is":
                if not (isinstance(have, dict) and have.get("type") == value):
                    return False
            elif op == "is_not":
                if have == value:
                    return False
            elif op == "in":
                ids = [v.get("id") if isinstance(v, dict) else v for v in value]
                got = have.get("id") if isinstance(have, dict) else have
                if got not in ids:
                    return False
            elif op == "contains":
                if not (isinstance(have, str) and value.lower() in have.lower()):
                    return False
        return True

    def find(self, entity_type, filters, fields=None, order=None):
        rows = [self._named(r) for r in self.db.get(entity_type, []) if self._match(r, filters)]
        for o in reversed(order or []):     # stable: last key first
            rows.sort(key=lambda r: (r.get(o["field_name"]) is None, r.get(o["field_name"])),
                      reverse=o.get("direction") == "desc")
        return rows

    def _named(self, row):
        """A copy, its links carrying the linked entity's name (as ShotGrid's do)."""
        out = dict(row)
        for key, value in row.items():
            if isinstance(value, dict) and value.get("type") and "name" not in value:
                linked = next((r for r in self.db.get(value["type"], [])
                               if r["id"] == value.get("id")), {})
                out[key] = dict(value, name=linked.get("code") or linked.get("name"))
        return out

    def find_one(self, entity_type, filters, fields=None):
        found = self.find(entity_type, filters, fields)
        return found[0] if found else None

    def create(self, entity_type, data):
        self.writes.append(("create", entity_type, data))
        return dict(self.add(entity_type, **dict(data)))

    def update(self, entity_type, entity_id, data, multi_entity_update_modes=None):
        self.writes.append(("update", entity_type, entity_id, data, multi_entity_update_modes))
        row = next(r for r in self.db[entity_type] if r["id"] == entity_id)
        for key, value in data.items():
            mode = (multi_entity_update_modes or {}).get(key)
            if mode == "add":
                ids = set(v["id"] for v in row.get(key) or [])
                row[key] = (row.get(key) or []) + [v for v in value if v["id"] not in ids]
            elif mode == "remove":
                gone = set(v["id"] for v in value)
                row[key] = [v for v in row.get(key) or [] if v["id"] not in gone]
            else:
                row[key] = value
        return dict(row)

    def batch(self, requests):
        out = []
        for r in requests:
            if r["request_type"] == "create":
                out.append(self.create(r["entity_type"], r["data"]))
            else:
                out.append(self.update(r["entity_type"], r["entity_id"], r["data"],
                                       r.get("multi_entity_update_modes")))
        return out

    def upload(self, entity_type, entity_id, path, field_name=None):
        self.writes.append(("upload", entity_type, entity_id, os.path.basename(path)))
        return 1

    def download_attachment(self, attachment, file_path=None):
        if attachment.get("fail"):
            raise RuntimeError("download failed")
        with open(file_path, "wb") as f:
            f.write(attachment["data"])
        return file_path

    # Schema: list fields' valid values (sg_status_list, sg_sequence_type)
    def schema_field_read(self, entity_type, field=None):
        if field is None:               # every field of the entity type
            return dict((f, {}) for t, f in list(self.schema) + sorted(self.made_fields)
                        if t == entity_type)
        values = self.schema.get((entity_type, field), [])
        return {field: {"properties": {"valid_values": {"value": list(values)}}}}

    def schema_field_update(self, entity_type, field, properties):
        self.writes.append(("schema", entity_type, field, properties))
        self.schema[(entity_type, field)] = list(properties["valid_values"])
        return True

    def schema_field_create(self, entity_type, data_type, display_name, properties=None):
        code = "sg_" + display_name.lower().replace(" ", "_")
        self.writes.append(("schema_create", entity_type, code, data_type, properties))
        self.made_fields.add((entity_type, code))
        return code
