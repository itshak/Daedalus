# Operation-by-operation acceptance evidence

This is a traceability record, not a complete acceptance certificate. All 33 native command rows have a dedicated unavailable/foreign-account readiness test in `test_native_command_acceptance.py`. All 29 reviewed-command routes also have synthetic two-account client receipt tests in `test_client.py` and scoped API ticket tests in `test_operation_previews.py`. The catalog test covers all 47 advertised operations and both auxiliary policy entries. Each reference below names a specific operation-related assertion; it does not mean that every UX criterion or positive/negative end-to-end scenario passed. The packaged app was exercised with a read-only synthetic backend. Actual live writes are deferred.

| Operation | Native gate / route | Operation-specific evidence (tests/…) | Outstanding acceptance |
| --- | --- | --- | --- |
| activateMiracle | Native gate + reviewed route | `test_native_task_editors.py::test_activate_miracle_is_real_wonder_table_not_static_fake_names` | Actual wonder choice; review cost/cooldown and common wonder mapping still need full UX acceptance. |
| activateShrine | Native gate + reviewed route | `test_native_task_editors.py::test_shrine_task_uses_verified_olympus_snapshot_not_fake_gods` | Verified shrine controls; shared god selection and repeat-state visual acceptance open. |
| alertAttacks | Native gate | `test_task_page.py::test_alert_requires_verified_prerequisites_before_gui_dispatch` | Prerequisite and confirmation; live notification health/delivery open. |
| alertLowWine | Native gate | `test_task_page.py::test_low_wine_alert_disables_inactive_transfer_and_preserves_draft` | Conditional controls; actual remaining-wine/source presentation and live delivery open. |
| attackBarbarians | Native gate + reviewed route | `test_task_page.py::test_attack_editor_native_waves_and_review` | Synthetic NPC review only; no live attack or execution tested. |
| autoBarbarians | Native gate + reviewed route | `test_task_page.py::test_grind_editor_named_cities_and_review` | Synthetic NPC review only; full stop-condition UX and common-policy acceptance open. |
| autoPirate | Native gate + reviewed route | `test_native_task_editors.py::test_auto_pirate_mode_switch_only_submits_verified_missions` | Mission-mode controls; schedule time labels and common schedule review open. |
| buyResources | Native gate + reviewed route | `test_native_task_editors.py::test_buy_market_uses_checked_real_quotes_with_live_limits` | Verified offers; independent live quotes and full shared-policy acceptance open. |
| checkForUpdate | Catalog boundary | `test_release_catalog.py::test_release_status_cache_and_no_secret_projection` | Bounded release metadata; actual installed/available update presentation needs owner review. |
| consolidateResources | Native gate + reviewed route | `test_native_task_editors.py::test_consolidation_has_source_city_checkboxes_destination_and_resource_matrix` | City/reserve controls and name mapping; full before/after route acceptance open. |
| constructBuilding | Native gate + reviewed route | `test_task_page.py::test_new_building_editor_inventory_and_review` | Verified options and review; actual slot choice/mapping and live construction start deferred. |
| constructionList | Native gate + reviewed route | `test_task_page.py::test_construction_suggests_absolute_levels_on_owned_slots_or_no_partial_plan` | Live one-level preview passed; target suggestions covered; reordering/supply policy and live execution open. |
| decaptchaConf | Catalog boundary | `test_admin_status.py::test_read_only_api_scope` | Protected status only; no CAPTCHA bypass or arbitrary provider configuration added. |
| developer | Catalog boundary | `test_desktop_parity.py::test_protected_admin_settings_scope` | Protected status only; dedicated diagnostics and usability review open. |
| distributeResources | Native gate + reviewed route | `test_task_page.py::test_shared_city_list_never_falls_back_to_all_or_partial` | Resource/city mapping; complete per-city balance preview UX and live transfer deferred. |
| donate | Native gate + reviewed route | `test_task_page.py::test_donate_once_requires_scoped_preview` | Scoped single donation review; project-level common policy and live mutation open. |
| donationBot | Native gate + reviewed route | `test_native_task_editors.py::test_donation_policies_use_actual_account_city_rows` | Verified city/project table; shared per-city rules and schedule acceptance open. |
| dumpWorld | Native gate + reviewed route | `test_world_reports.py::test_managed_dump_uses_aggregate_projection_and_zero_radius` | Report projection and map control; progress/redundant scan UX open. |
| fillCityWarehouse | Native gate + reviewed route | `test_native_task_editors.py::test_fill_preview_unlocks_reviewed_start_and_failure_is_visible` | Synthetic fill preview and start signal; additional source/reserve/fill-target controls and live shipment open. |
| getStatus | Catalog boundary | `test_desktop_account_scopes.py::test_multi_account_status_partial_result_is_not_fabricated` | Partial status handling; full overview freshness acceptance open. |
| importExportCookie | Catalog boundary | `test_native_browser_handoff.py::test_busy_worker_and_cancelled_native_browser_never_force_session_recovery` | Protected handoff/recovery; no credential export or live login in this run. |
| killTasks | Catalog boundary | `test_task_page.py::test_task_listing_stop_only_selected_managed_id` | Individual managed stop; unified cross-account monitor and cancel/stop UX open. |
| loadCustomModule | Catalog boundary | `test_desktop_parity.py::test_protected_admin_settings_scope` | Protected boundary; arbitrary module execution intentionally not exposed. |
| loginDaily | Native gate + reviewed route | `test_task_page.py::test_shared_daily_rewards_map_selected_owned_cities_and_static_options` | Reward city and static option mapping; eligibility and live reward collection open. |
| logs | Catalog boundary | `test_desktop_account_scopes.py::test_activity_is_bounded_filtered_and_does_not_expose_unrecognized_messages` | Filtered/redacted activity; five focused receipt-history cases verify stale-page retention, failed pagination retry, duplicate-load blocking and account/filter/backend isolation. Broader live log UX remains open. |
| modifyAcademyWorkers | Native gate + reviewed route | `test_native_workers.py::test_worker_reviewed_api_and_cross_operation_scope` | Nine eligible sampled academy previews passed live; shared native editor and actual effects remain distinct. |
| modifyProduction | Native gate + reviewed route | `test_desktop_worker_presets.py::test_maximum_presets_are_automatic_and_account_bound` | Both maximum modes and native cancel passed live across ten sampled accounts; actual assignments deferred. |
| modifyTempleWorkers | Native gate + reviewed route | `test_native_workers.py::test_worker_unknown_current_and_missing_building` | Missing building path; no eligible temple in ten sampled cities; live preview/effects open. |
| proxyConf | Catalog boundary | `test_desktop_parity.py::test_proxy_profile_editor_rejects_foreign_status_and_busy_account` | Protected profiles and busy-account blocking; live configuration change deferred. |
| reorganizeCityBuildings | Native gate + reviewed route | `test_task_page.py::test_layout_editor_two_owned_cities_and_review` | Verified owned template review; visual layout diff acceptance and live changes open. |
| research | Native gate + reviewed route | `test_native_task_editors.py::test_research_task_uses_real_academy_rows_not_city_json` | Real academy controls; full shared research choice mapping/live spend open. |
| resourceTransportManager | Native gate + reviewed route | `test_task_page.py::test_transport_policy_maps_only_owned_targets_in_active_strategy` | Both owned-city strategies; independent external lookup, full route preview and live shipment open. |
| searchForIslandSpaces | Native gate + reviewed route | `test_native_task_editors.py::test_external_island_monitor_requires_matching_verified_response` | Verified island scope; filters/schedule/output acceptance open. |
| sellResources | Native gate + reviewed route | `test_native_task_editors.py::test_sell_market_editor_lists_only_current_quote_or_valid_price` | Verified quotes; shared quantity/reserve policy and live trade open. |
| sendResources | Native gate + reviewed route | `test_native_task_editors.py::test_shipment_requires_current_capacity_ticket` | Route/capacity review and complete owned-name route suggestions, preserved amounts, independent overrides and fresh tickets exercised through synthetic native controls and typed client; unresolved/external destinations require manual selection or fresh lookup. Live transfer remains deferred. |
| shipMovements | Catalog boundary | `test_native_military.py::test_verified_military_and_movements_are_read_only` | Read-only scoped data; combined visual freshness and live report acceptance open. |
| show_proxy | Catalog boundary | `test_admin_status.py::test_worker_projection_no_secrets_and_no_writes` | Redacted read-only projection; actual protected profile display acceptance open. |
| stationArmy | Native gate + reviewed route | `test_task_page.py::test_station_editor_all_origins_and_both_categories` | Own-city and category policy; complete multi-account review and live movement deferred. |
| tavernManager | Native gate + reviewed route | `test_native_task_editors.py::test_tavern_editor_displays_actual_wine_and_manages_all_or_selected` | Wine/tavern controls; shared city table and one-time/recurring impact acceptance open. |
| testDiscordBot | Native gate | `test_native_notifications.py::test_notification_single_provider_no_replay` | Mock provider receipt; explicit one-account boundary; real delivery deferred. |
| testTelegramBot | Native gate | `test_native_notifications.py::test_notification_single_provider_no_replay` | Mock provider receipt; explicit one-account boundary; real delivery deferred. |
| trainArmy | Native gate + reviewed route | `test_native_task_editors.py::test_reviewed_recruitment_widget_rounds_and_selected_cities` | Real recruitment fixture controls; common unit choices and actual recruitment deferred. |
| update | Catalog boundary | `test_release_version.py::test_beta_release_checks_exact_revision_and_checksum` | Release integrity checks; no arbitrary engine update from GUI. |
| updateDiscordData | Catalog boundary | `test_notification_settings.py::test_encrypted_settings_use_single_ticket_and_fixed_provider` | Protected provider settings; live destination mutation deferred. |
| updateTelegramData | Catalog boundary | `test_notification_settings.py::test_encrypted_settings_use_single_ticket_and_fixed_provider` | Protected provider settings; live destination mutation deferred. |
| UpgradeUnits | Native gate + reviewed route | `test_native_task_editors.py::test_workshop_editor_loads_real_unit_levels_and_refuses_cross_city_data` | Actual unit levels and scope rejection; common upgrade mapping/live spend open. |
| vacationMode | Native gate + reviewed route | `test_task_page.py::test_vacation_editor_blocks_recovery_and_active_jobs` | Idle-account/explicit consent guard; no live vacation activation. |
| viewArmy | Catalog boundary | `test_native_military.py::test_native_military_page_all_accounts_is_read_only_and_context_isolated` | Combined scope isolation; live military report acceptance open. |
| webServer | Catalog boundary | `test_desktop_parity.py::test_protected_admin_settings_scope` | Protected deployment boundary; arbitrary engine service launch intentionally unavailable. |

## Screen coverage

| Screen | Specific evidence | Outstanding |
| --- | --- | --- |
| Overview | `test_desktop_redesign.py::test_home_prioritizes_live_account_and_navigation_has_real_actions` | Full visual freshness acceptance |
| Accounts | `test_desktop_account_scopes.py::test_compact_accounts_recovery_actions_fit_without_overlap` | Baseline and recovery UX review |
| Warehouses | `test_desktop_parity.py::test_warehouse_report_survives_same_backend_health_refresh` | Real 65-row native refresh passed; owner export comparison remains |
| Production | `test_desktop_worker_presets.py::test_maximum_presets_are_automatic_and_account_bound` | Both ten-account live previews passed; real mutations and temple deferred |
| Military | `test_native_military.py::test_native_military_page_all_accounts_is_read_only_and_context_isolated` | Live report and freshness review |
| Automations | `test_desktop_redesign.py::test_guided_chooser_is_complete_and_responsive` | Full per-operation input/preview/receipt acceptance |
| Tasks | `test_task_page.py::test_reopened_batch_history_is_read_only_and_keeps_parent_summary` | Unified monitor and synchronized history |
| Connection | `test_desktop_account_scopes.py::test_connection_progress_and_errors_never_echo_backend_secrets` | Installed-client compatibility UX review |
| Settings/appearance | `test_desktop_parity.py::test_settings_sections_keep_common_account_and_scope_visible` | Baseline screenshots and keyboard review |

The exact 49-row manifest membership and referenced test names were checked against tracked source. Remaining criteria stay open in tasks.md.
