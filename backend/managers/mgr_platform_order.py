"""Profile-owned list. Only an explicit launch projects it into RimWorld's ModsConfig.xml."""
from pathlib import Path
from xml.etree import ElementTree
from lxml import etree
from backend.load_order import parse_load_order_file
from backend.load_order.package_tokens import build_steam_package_token, parse_package_token

from backend.managers.launch_recovery import find_launch_recovery
from backend.managers.mgr_load_order import (
    EXPORT_FORMAT_MODSCONFIG, EXPORT_FORMAT_RML, LoadOrderManager, _BACKUP_LOCK,
)
from backend.utils.logger import logger
from backend.managers.version_locks import read_locks, validate_launch, validate_sources


class PlatformLoadOrderManager(LoadOrderManager):
    @property
    def platform_path(self) -> Path:
        return Path(self.backup_root) / 'RimCrow_Active.rml'

    def read_active_mods(self, mods_config_file_path=None):
        # Explicit paths are always imports, including reading the game's own XML.
        if mods_config_file_path:
            return super().read_active_mods(str(mods_config_file_path))
        with _BACKUP_LOCK:
            path = self.platform_path
            if not path.exists():
                disk = super().read_active_mods()
                recovered = find_launch_recovery(self, disk)
                if recovered:
                    logger.info("已确认游戏重置配置，使用启动前清单初始化平台列表，共 %d 项", len(recovered['active_mods']))
                    disk = super().read_active_mods(str(path.with_name('Latest_ModList.rml')))
                    if disk.get('errors') or not disk.get('active_mods'):
                        raise ValueError("启动前清单读取失败")
                if disk.get('errors') or not disk.get('active_mods'):
                    # A new game can legitimately have no XML yet. Never seed from a failed parse.
                    return disk
                self._write_rml_file(str(path), disk['mods'])
            result = super().read_active_mods(str(path))
            if result.get('errors') or result.get('format') != EXPORT_FORMAT_RML:
                raise ValueError("平台启用清单读取失败，请从备份恢复 RimCrow_Active.rml")
            result["keep_inactive"] = sorted(self._kept_inactive())
            return result

    def read_inventory_order(self, visible):
        """Read the platform list for the inventory without building an import report."""
        with _BACKUP_LOCK:
            path = self.platform_path
            if not path.exists():
                # First run keeps the regular bootstrap and reset-recovery logic.
                return self.read_active_mods()
            stamp = int(path.stat().st_mtime * 1000)
            parsed = parse_load_order_file(str(path))
            if parsed.errors or parsed.format != EXPORT_FORMAT_RML:
                raise ValueError("平台启用清单读取失败，请从备份恢复 RimCrow_Active.rml")
            entries = self._build_mod_entries(parsed.package_ids, parsed.package_tokens)
            variants = {parse_package_token(row["package_id"]).canonical_package_id:
                        bool(row.get("coexist_workshop_variant")) for row in visible}
            # Match _enrich_mod_entries: preserve preferences for missing mods,
            # drop stale Steam tokens only for a known single installation.
            ids = [entry["package_id"] if variants.get(entry["package_id"]) is False
                   else entry["package_token"] for entry in entries]
            return dict(active_mods=ids, modify_time=stamp, keep_inactive=sorted(self._kept_inactive()),
                        version_token=self._build_version_token(str(path), ids, modify_time=stamp))

    def workshop_pin_candidates(self, visible, selected_hashes):
        """Remember bare entries which actually resolve to a selected Workshop asset."""
        with _BACKUP_LOCK:
            if not self.platform_path.is_file():
                return set()
            bare = {token.canonical_package_id for field in ElementTree.parse(self.platform_path).findall("./meta/modIds/li")
                    if (token := parse_package_token(field.text)).source_preference == "any"}
        return {pid for mod in visible
                if mod.get("store") == "workshop" and mod.get("path_hash") in selected_hashes
                and (pid := parse_package_token(mod.get("package_id")).canonical_package_id) in bare}

    def pin_workshop_sources(self, candidates):
        """Patch both ID columns of the latest platform file, never a draft or ModsConfig."""
        if not candidates:
            return 0
        with _BACKUP_LOCK:
            candidates = set(candidates).difference(read_locks(self))
            path = self.platform_path
            tree = etree.parse(str(path), etree.XMLParser(resolve_entities=False, no_network=True))
            columns = [tree.findall("./meta/modIds/li"), tree.findall("./modList/ids/li")]
            if not columns[0] or [i.text for i in columns[0]] != [i.text for i in columns[1]]:
                raise ValueError("平台清单的两列模组编号不一致，已保留原文件")
            count = 0
            for first, second in zip(*columns):
                token = parse_package_token(first.text)
                if token.source_preference == "any" and token.canonical_package_id in candidates:
                    first.text = second.text = build_steam_package_token(token.canonical_package_id)
                    count += 1
            if count:
                self._write_xml_tree_atomically(tree, str(path))
                logger.info("本地共存后保留工坊来源: profile=%s count=%d", self.context.profile_id, count)
            return count

    def _kept_inactive(self, *, include_active=False):
        if not self.platform_path.is_file():
            return set()
        root = ElementTree.parse(self.platform_path)
        fields = root.findall("./rimCrowKeepInactive/li")
        if include_active:
            fields.extend(root.findall("./meta/modIds/li"))
        return {pid for node in fields if (pid := parse_package_token(node.text or "").canonical_package_id)}

    def save_active_mods(self, active_ids, target_path=None, trigger_dialog=False, is_dirty=True,
                         export_format=EXPORT_FORMAT_MODSCONFIG, **kwargs):
        if target_path or trigger_dialog or export_format != EXPORT_FORMAT_MODSCONFIG:
            return super().save_active_mods(active_ids, target_path, trigger_dialog, is_dirty,
                                            export_format=export_format, **kwargs)
        with _BACKUP_LOCK:
            self.last_backup_error = ""
            versions = read_locks(self)
            validate_sources(versions, active_ids)
            entries = self._build_export_entries(active_ids, export_format=EXPORT_FORMAT_RML)
            if is_dirty and self.platform_path.exists():
                self._create_backup(str(self.platform_path))
            # Preserve explicit removals across restarts. Source swaps keep the package enabled.
            kept = self._kept_inactive(include_active=True)
            expected = [entry.get("export_package_id") or entry["package_id"] for entry in entries]
            kept.difference_update(parse_package_token(token).canonical_package_id for token in expected)
            validate_sources(versions, expected)
            self._write_rml_file(str(self.platform_path), entries, keep_inactive=kept, version_locks=versions)
            actual = [node.text for node in ElementTree.parse(self.platform_path).findall("./meta/modIds/li")]
            if actual != expected:
                raise OSError("平台启用清单回读与保存内容不一致")
            return True

    def sync_to_game(self, trial_request=None):
        """Called after deployment and before both Steam and direct launches."""
        with _BACKUP_LOCK:
            result = self.read_active_mods()
            ids = result.get('active_mods') or []
            if result.get('errors') or not ids:
                raise ValueError("没有可同步的平台启用清单，请先检查当前环境")
            if trial_request is not None:
                from backend.managers.trial_lab import trial_ids
                ids = trial_ids(self, trial_request)
            validate_launch(self, ids)
            game_path = self.context.mods_config_file
            if not game_path:
                raise ValueError("当前环境没有可用的游戏配置目录")
            disk = super().read_active_mods(str(game_path))
            # Save the old game list only when it actually differs. Refresh Latest on every launch.
            if not super().save_active_mods(ids, is_dirty=(ids != disk.get('active_mods'))):
                raise OSError("同步游戏加载顺序失败")
            written = super().read_active_mods(str(game_path))
            if written.get('errors') or written.get('active_mods') != ids:
                raise OSError("游戏配置与平台启用清单不一致，已停止启动")
            return True
