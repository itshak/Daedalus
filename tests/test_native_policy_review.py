"""Account-specific observations and strict policy drafts."""
from unittest.mock import Mock

import pytest

from daedalus.accounts import Account
from daedalus.native_policy_review import (
    observe_policy,
    policy_draft,
    policy_summary,
    validate_policy_observation,
)
from daedalus.reviewed_batch import BATCH_REVIEW_TASKS

ACCOUNT = Account("alpha", "s1-en", "Mine", "Mine", True)
ACADEMY = {"city_id": 101, "city_name": "Athens", "crystal": 300000, "cooldown": False, "can_experiment_now": True}
TAVERN = {"city_id": 101, "city_name": "Athens", "wine": 500, "serving_level": 2, "wine_per_hour": 10, "has_tavern": True, "serving_options": [[0,0],[1,5],[2,10],[3,15]]}
MIRACLE = {"city_id": 101, "temple_city": "Athens", "island_id": "4", "wonder": "1", "wonder_name": "Wonder", "level": 3, "available": False, "available_in_seconds": 60}
SHRINE = {"city_id": 101, "city_name": "Athens", "position": 1, "favor": 200}
UPGRADE = {"unit_id": "301", "name": "Unit", "upgrade_type": "offensive", "description": "Attack", "current_level": 1, "max_level": 4}


@pytest.mark.parametrize(("task","draft","method","data"),[
    ("research", {"cities_ids":["101"],"qty":1}, "academies", {"academies":[ACADEMY]}),
    ("research", {"study_choice":{"index":1,"name":"Study","research_type":"science"}}, "academies", {"studies":[{"index":1,"name":"Study","research_type":"science"}]}),
    ("tavernManager", {"cities_ids":[101],"run_hours":2,"notification_mode":2}, "taverns", {"taverns":[TAVERN]}),
    ("activateMiracle", {"wonder":"1","iterations":2}, "miracles", {"miracles":[MIRACLE]}),
    ("activateShrine", {"godids":[1,2],"mode":1,"times":2}, "shrine_status", {"shrine":SHRINE}),
    ("UpgradeUnits", {"jobs":[{"city_id":101,"upgrades":[{"unitId":"301","upgradeType":"offensive","target":3}]}]}, "workshop_upgrades", {"upgrades":[UPGRADE]}),
])
def test_policy_is_observed_and_batchable(task,draft,method,data):
    ipc=Mock()
    getattr(ipc,method).return_value=data
    clean=policy_draft(task,draft)
    result=observe_policy(ipc,ACCOUNT,task,clean)
    assert validate_policy_observation(task,clean,result)==result
    assert policy_summary(task,clean,result)
    assert task in BATCH_REVIEW_TASKS
    getattr(ipc,method).assert_called_once_with(ACCOUNT,*([101] if task=="UpgradeUnits" else []))
    assert len(ipc.mock_calls)==1


def test_foreign_academy_and_changed_upgrade_rejected():
    ipc=Mock()
    ipc.academies.return_value={"academies":[{**ACADEMY,"city_id":999}]}
    with pytest.raises(ValueError):
        observe_policy(ipc,ACCOUNT,"research",policy_draft("research",{"cities_ids":[101],"qty":1}))
    ipc.workshop_upgrades.return_value={"upgrades":[{**UPGRADE,"current_level":3}]}
    with pytest.raises(ValueError):
        observe_policy(ipc,ACCOUNT,"UpgradeUnits",{"jobs":[{"city_id":101,"upgrades":[{"unitId":"301","upgradeType":"offensive","target":3}]}]})
    with pytest.raises(ValueError):
        policy_draft("activateShrine",{"godids":[1,1],"mode":1,"times":2})


def test_fixed_tavern_revalidated():
    from daedalus.tavern_choices import fixed_tavern_review
    draft={"run_hours":0,"fixed_servings":fixed_tavern_review([TAVERN],100)}
    ipc=Mock()
    ipc.taverns.return_value={"taverns":[TAVERN]}
    assert observe_policy(ipc,ACCOUNT,"tavernManager",draft)=={"fixed_servings":draft["fixed_servings"]}
    ipc.taverns.return_value={"taverns":[{**TAVERN,"serving_level":1,"wine_per_hour":5}]}
    with pytest.raises(ValueError):
        observe_policy(ipc,ACCOUNT,"tavernManager",draft)

def test_research_preview_fixed_and_automatic_budget_is_observation_only():
    fixed = policy_draft("research", {"cities_ids": [101], "qty": 3})
    summary = policy_summary("research", fixed, {"academies": [ACADEMY]})
    assert "900,000 crystal" in summary
    assert "Current-stock shortfall: 600,000" in summary
    assert "Fixed run stops if crystal runs out" in summary
    assert "Ready now" in summary
    assert "no exact completion time or verified debit" in summary
    rows = [ACADEMY, {**ACADEMY, "city_id": 102, "city_name": "Sparta", "crystal": 200000,
                     "cooldown": True, "can_experiment_now": False},
            {**ACADEMY, "city_id": 103, "city_name": "Olympia", "cooldown": True, "can_experiment_now": False},
            {**ACADEMY, "city_id": 104, "city_name": "Thebes", "can_experiment_now": False}]
    automatic = policy_draft("research", {"cities_ids": [101, 102, 103, 104]})
    summary = policy_summary("research", automatic, {"academies": rows})
    assert "no fixed total spend" in summary
    assert "Insufficient crystal" in summary
    assert "Cooling down" in summary
    assert "eligibility unconfirmed" in summary
    choice = {"index": 1, "name": "Study", "research_type": "science"}
    assert "Research cost and completion time are not reported" in policy_summary(
        "research", {"study_choice": choice}, {"study": choice})

def test_faith_review_distinguishes_fixed_budget_recurring_and_unknown_cost():
    miracle = policy_summary("activateMiracle", {"wonder": "1", "iterations": 2}, {"miracle": MIRACLE})
    assert "Cooldown: 60 seconds" in miracle and "Requested activations: 2" in miracle
    assert "Faith cost and exact completion time are not reported" in miracle
    for mode, times in ((1, 3), (2, 0), (3, 3)):
        draft = policy_draft("activateShrine", {"godids": [1, 2], "mode": mode, "times": times})
        observation = {"shrine": {**SHRINE, "favor": 150}, "favor_per_cycle": 200}
        summary = policy_summary("activateShrine", draft, observation)
        assert "First-cycle shortfall: 50" in summary
        assert ("600 favour" in summary) == (mode != 2)
        assert ("current-stock shortfall: 450" in summary) == (mode != 2)
        assert ("no fixed total spend" in summary) == (mode != 1)
        assert "exact activation times are not verified" in summary


def test_tavern_review_distinguishes_gross_duration_and_fixed_hourly_cost():
    from daedalus.tavern_choices import fixed_tavern_review

    ipc = Mock()
    ipc.taverns.return_value = {"taverns": [TAVERN, {**TAVERN, "city_id": 102, "city_name": "Sparta",
        "wine_per_hour": 0, "serving_level": 0}]}
    draft = policy_draft("tavernManager", {"run_hours": 2, "notification_mode": 3})
    summary = policy_summary("tavernManager", draft, observe_policy(ipc, ACCOUNT, "tavernManager", draft))
    assert "Repeat equilibrium check every 2 hour(s)" in summary
    assert "Notifications: none" in summary and "50h 00m" in summary
    assert "no serving consumption" in summary and "not a depletion forecast" in summary
    fixed = {"run_hours": 0, "fixed_servings": fixed_tavern_review([TAVERN], 100)}
    summary = policy_summary("tavernManager", fixed, {"fixed_servings": fixed["fixed_servings"]})
    assert "Total gross wine/hour: 10 → 15" in summary
    assert "No recurring schedule" in summary
    assert "net depletion" in summary


def test_workshop_review_counts_level_increases_without_inventing_cost():
    draft = {"jobs": [{"city_id": 101, "upgrades": [{"unitId": "301", "upgradeType": "offensive", "target": 3}]}]}
    summary = policy_summary("UpgradeUnits", draft, {"city_id": 101, "upgrades": [{**UPGRADE, "target": 3}]})
    assert "Total requested level increases: 2" in summary
    assert "Upgrade costs, queue duration and future affordability are not reported" in summary

@pytest.mark.parametrize("inputs", [
    {"wine_spendings": True, "wine_press_level": 0, "wine_producer": True},
    {"wine_spendings": 10, "wine_press_level": 101, "wine_producer": False},
    {"wine_spendings": 10, "wine_press_level": 0, "wine_producer": 1},
])
def test_wine_alert_observation_rejects_invalid_inputs(inputs):
    from daedalus.tavern_choices import wine_alert_snapshot

    with pytest.raises(ValueError, match="Invalid wine alert inputs"):
        wine_alert_snapshot([{**TAVERN, "alert_inputs": inputs}])
