#! /usr/bin/env python3
# -*- coding: utf-8 -*-

import traceback

from ikabot.config import *
from ikabot.helpers.botComm import *
from ikabot.helpers.decorators import configurator, task
from ikabot.helpers.getJson import getCity
from ikabot.helpers.gui import banner
from ikabot.helpers.pedirInfo import *
from ikabot.helpers.planRoutes import executeRoutes
from ikabot.helpers.process import set_child_mode
from ikabot.helpers.resources import *
from ikabot.helpers.signals import setInfoSignal
from ikabot.helpers.taskConfig import asBool, requireOwnCity, getCityById
from ikabot.helpers.previewReads import preview_reads
from ikabot.helpers.varios import addThousandSeparator, getDateTime
from ikabot.function.sendResources import RESOURCE_KEYS


MODES = ("even", "producers")


def plan_routes(session, resource_type, mode, cities_ids):
    """The shipments that distribute a resource among some of the user's cities
    Parameters
    ----------
    session : ikabot.web.session.Session
    resource_type : int
        0 to 4 (wood, wine, marble, crystal, sulfur)
    mode : str
        "even": the same amount in every city; "producers": from the cities that
        produce the resource to the ones that do not
    cities_ids : list[str]

    Returns
    -------
    routes : list
        as executeRoutes takes them; ValueError when there is nothing to send
    """
    _, cities = getIdsOfCities(session)
    if mode == "even":
        routes = distribute_evenly(session, resource_type, cities_ids, cities)
    else:
        routes = distribute_unevenly(session, resource_type, cities_ids, cities)
    if not routes:
        raise ValueError("there is nothing to distribute: the cities already have about the same {}, or their ports are blockaded".format(
            RESOURCE_KEYS[resource_type]))
    return routes


def reviewed_distribution_routes(routes):
    return [{"from": int(r[0]["id"]), "to": int(r[1]["id"]), "resources": list(r[3:])}
            for r in routes]


@preview_reads
def preview_distribution(session, draft):
    from ikabot.function.sendResources import preview_native_shipments

    clean, planned = _prepare_distribution(session, **draft)
    routes = reviewed_distribution_routes(planned)
    plan = preview_native_shipments(session, routes, clean["useFreighters"])
    # Reuse the request-local city observations already used by the allocator
    # and shipment planner. This is presentation data, not a second allocator.
    owned_ids, owned = getIdsOfCities(session)
    ids = clean["cities_ids"] if clean["cities_ids"] is not None else owned_ids
    index = RESOURCE_KEYS.index(clean["resource"])
    balances = []
    for cid in ids:
        city = getCityById(session, cid)
        if str(city["id"]) != str(cid):
            raise ValueError("Distribution city identity changed")
        stock = city["availableResources"][index]
        space = city["freeSpaceForResources"][index]
        if any(type(n) is not int or not 0 <= n <= 10**15 for n in (stock, space)):
            raise ValueError("Invalid distribution inventory")
        balances.append({"city_id": int(cid), "name": decodeUnicodeEscape(owned[str(cid)]["name"])[:120],
                         "stock": stock, "space": space})
    plan["city_balances"] = balances
    return plan


@preview_reads
def _reviewed_distribution_shipments(session, resource_type, mode, ids, reviewed_routes, useFreighters):
    """Revalidate approved fixed cargo using fresh upstream observations.

    Production and consumption change continuously. Do not rerun the
    allocator and compare its new quantities to an already approved plan.
    """
    from ikabot.function.sendResources import prepare_sendResources

    owned, inventory = getIdsOfCities(session)
    selected = set(map(str, ids))
    if not selected <= set(map(str, owned)):
        raise ValueError("Reviewed distribution city no longer owned")
    if not isinstance(reviewed_routes, list) or not 1 <= len(reviewed_routes) <= 20:
        raise ValueError("Invalid reviewed distribution routes")
    pairs = set()
    for r in reviewed_routes:
        if (not isinstance(r, dict) or set(r) != {"from", "to", "resources"}
                or any(type(r[k]) is not int or str(r[k]) not in selected for k in ("from", "to"))
                or r["from"] == r["to"] or (r["from"], r["to"]) in pairs
                or not isinstance(r["resources"], list) or len(r["resources"]) != 5
                or any(type(n) is not int or n < 0 or n > 10**9
                       or (n and j != resource_type) for j, n in enumerate(r["resources"]))
                or not any(r["resources"])):
            raise ValueError("Invalid reviewed distribution route")
        pairs.add((r["from"], r["to"]))
        if mode == "producers" and (
                int(inventory[str(r["from"])]["tradegood"]) != resource_type
                or int(inventory[str(r["to"])]["tradegood"]) == resource_type):
            raise ValueError("Reviewed producer or recipient changed")
    checked = prepare_sendResources(session, reviewed_routes, useFreighters)["routes"]
    observed = {}
    sent, received = {}, {}
    shipments = []
    for row in checked:
        origin, dest = str(row["from"]), str(row["to"])
        for cid in (origin, dest):
            if cid not in observed:
                city = getCityById(session, cid)
                if str(city.get("id")) != cid or city.get("harbourOccupied"):
                    raise ValueError("Reviewed city unavailable")
                observed[cid] = city
        source, target = observed[origin], observed[dest]
        amount = row["resources"][resource_type]
        sent[origin] = sent.get(origin, 0) + amount
        received[dest] = received.get(dest, 0) + amount
        stock = source["availableResources"][resource_type]
        reserve = source["wineConsumptionPerHour"] + 1 if mode == "producers" and resource_type == 1 else 0
        if sent[origin] > max(0, stock - reserve):
            raise ValueError("Reviewed distribution source stock insufficient")
        if received[dest] > target["freeSpaceForResources"][resource_type]:
            raise ValueError("Reviewed distribution destination space insufficient")
        shipments.append((source, target, target["islandId"], *row["resources"]))
    return shipments


def prepare_distributeResources(session, resource, mode="even", cities_ids=None, useFreighters=False, routes=None, reviewed_routes=None):
    clean, _ = _prepare_distribution(session, resource, mode, cities_ids, useFreighters, routes, reviewed_routes)
    return clean


def _prepare_distribution(session, resource, mode="even", cities_ids=None, useFreighters=False, routes=None, reviewed_routes=None):
    """Checks the config of a distributeResources task started from the CLI
    Parameters
    ----------
    session : ikabot.web.session.Session
    resource : str
        wood, wine, marble, crystal or sulfur
    mode : str
        "even" or "producers"
    cities_ids : list or None
        the cities taking part; None is all of them
    useFreighters : bool
    routes : list
        an older menu saved the shipments instead of what to distribute

    Returns
    -------
    config : dict
    """
    if routes is not None:
        raise ValueError(
            "this config was saved by an older menu and holds the shipments calculated back then: "
            'start the task again with "resource", "mode" and "cities_ids"'
        )
    name = str(resource).strip().lower()
    if name not in RESOURCE_KEYS:
        raise ValueError("resource must be one of {}, got {!r}".format(", ".join(RESOURCE_KEYS), resource))
    resource_type = RESOURCE_KEYS.index(name)
    mode = str(mode).strip().lower()
    if mode not in MODES:
        raise ValueError('mode must be "even" (the same amount in every city) or "producers" '
                         "(from the cities that produce it to the ones that do not), got {!r}".format(mode))
    if mode == "producers" and resource_type == 0:
        raise ValueError('every city produces wood: use mode "even"')

    own_ids, cities = getIdsOfCities(session)
    if cities_ids is None:
        ids = list(own_ids)
    else:
        if not isinstance(cities_ids, (list, tuple)):
            raise ValueError("cities_ids must be a list of city ids, got {!r}".format(cities_ids))
        ids = []
        for i, city_id in enumerate(cities_ids):
            city_id = requireOwnCity(session, city_id, "cities_ids[{}]".format(i))
            if city_id not in ids:
                ids.append(city_id)
    if len(ids) < 2:
        raise ValueError("cities_ids needs at least 2 cities, got {}".format(len(ids)))
    if mode == "producers":
        producers = [i for i in ids if int(cities[i]["tradegood"]) == resource_type]
        if not producers:
            raise ValueError("none of the cities produces {}".format(name))
        if len(producers) == len(ids):
            raise ValueError("every city produces {}: there is nowhere to send it".format(name))

    current_routes = (plan_routes(session, resource_type, mode, ids) if reviewed_routes is None
                      else _reviewed_distribution_shipments(session, resource_type, mode, ids,
                                                            reviewed_routes, asBool(useFreighters, "useFreighters")))
    return {
        "resource": name,
        "mode": mode,
        "cities_ids": None if cities_ids is None else ids,
        "useFreighters": asBool(useFreighters, "useFreighters"),
        **({"reviewed_routes": reviewed_routes} if reviewed_routes is not None else {}),
    }, current_routes


@task("distributeResources", prepare=prepare_distributeResources)
def do_it(session, resource, mode="even", cities_ids=None, useFreighters=False, routes=None, reviewed_routes=None):
    """
    Parameters
    ----------
    session : ikabot.web.session.Session
    resource : str
        wood, wine, marble, crystal or sulfur
    mode : str
        "even" or "producers"
    cities_ids : list or None
        None is all the cities
    useFreighters : bool
    routes : list
        the shipments, from a task started by an older menu
    """
    if routes is not None:
        # started by an older menu: resource is 0 to 4 and the shipments are ready
        setInfoSignal(session, "\nDistribute {}\n".format(materials_names[resource]))
        executeRoutes(session, routes, useFreighters)
        return

    resource_type = RESOURCE_KEYS.index(resource)
    setInfoSignal(session, "\nDistribute {}\n".format(materials_names[resource_type]))
    ids = cities_ids if cities_ids is not None else getIdsOfCities(session)[0]
    # the amounts are those of now, not those of when the task was saved
    try:
        routes = (plan_routes(session, resource_type, mode, [str(i) for i in ids])
                  if reviewed_routes is None else _reviewed_distribution_shipments(
                      session, resource_type, mode, ids, reviewed_routes, useFreighters))
    except ValueError as e:
        if reviewed_routes is not None:
            raise
        msg = "Distribute {}: {}".format(resource, e)
        session.setStatus(msg)
        sendToBot(session, msg)
        return
    if reviewed_routes is not None:
        from ikabot.helpers import pedirInfo

        def verify_owned(index):
            pedirInfo.ids_cache = None
            requireOwnCity(session, reviewed_routes[index]["from"], "Origin")
            requireOwnCity(session, reviewed_routes[index]["to"], "Destination")
        executeRoutes(session, routes, useFreighters, verify_recipient=verify_owned)
    else:
        executeRoutes(session, routes, useFreighters)
    session.setStatus("Distributed {} in {} shipments @{}".format(resource, len(routes), getDateTime()))


@configurator
def distributeResources(session, event, stdin_fd, predetermined_input):
    """
    Parameters
    ----------
    session : ikabot.web.session.Session
    event : multiprocessing.Event
    stdin_fd: int
    predetermined_input : multiprocessing.managers.SyncManager.list
    """
    try:
        banner()

        print("What type of ships do you want to use? (Default: Trade ships)")
        print("(1) Trade ships")
        print("(2) Freighters")
        shiptype = read(min=1, max=2, digit=True, empty=True)
        if shiptype == '':
            shiptype = 1
        if shiptype == 1:
            useFreighters = False
        elif shiptype == 2:
            useFreighters = True
        print("What resource do you want to distribute?")
        print("(0) Exit")
        for i in range(len(materials_names)):
            print("({:d}) {}".format(i + 1, materials_names[i]))
        resource = read(min=0, max=5)
        if resource == 0:
            return None
        resource -= 1

        if resource == 0:
            evenly = True
        else:
            print("\nHow do you want to distribute the resources?")
            print("1) From cities that produce them to cities that do not")
            print("2) Distribute them evenly among all cities")
            type_distribution = read(min=1, max=2)
            evenly = type_distribution == 2
        distribution_msg = 'Select the cities to participate in the distribution:'
        cities_ids, cities = ignoreCities(session, msg=distribution_msg)

        mode = "even" if evenly else "producers"
        try:
            routes = plan_routes(session, resource, mode, cities_ids)
        except ValueError as e:
            print("\n{}.".format(str(e).capitalize()))
            enter()
            return None

        banner()
        print("\nThe following shipments will be made:\n")
        for route in routes:
            print(
                "{} -> {} : {} {}".format(
                    route[0]["name"],
                    route[1]["name"],
                    route[resource + 3],
                    materials_names[resource],
                )
            )  # displays all routes to be executed in console

        print("\nProceed? [Y/n]")
        rta = read(values=["y", "Y", "n", "N", ""])
        if rta.lower() == "n":
            return None

    except KeyboardInterrupt:
        return None

    # the task works out the shipments again when it starts: the config only holds what to distribute
    return {
        "session": session,
        "resource": RESOURCE_KEYS[resource],
        "mode": mode,
        "cities_ids": cities_ids,
        "useFreighters": useFreighters,
    }


def distribute_evenly(session, resource_type, cities_ids, cities):
    """
    Parameters
    ----------
    session : ikabot.web.session.Session
    resource_type : int
    """
    resourceTotal = 0

    originCities = {}
    destinationCities = {}
    allCities = {}
    for cityID in cities_ids:

        html = session.get(
            city_url + cityID
        )  # load html from the get request for that particular city
        city = getCity(html)  # convert the html to a city object
        if city.get("harbourOccupied"):
            continue

        resourceTotal += city["availableResources"][
            resource_type
        ]  # the cities resources are added to the total
        allCities[cityID] = city  # adds the city to all cities

    if len(allCities) < 2:
        return []

    # if a city doesn't have enough storage to fit resourceAverage
    # ikabot will send enough resources to fill the store to the max
    # then, resourceAverage will be recalculated
    resourceAverage = resourceTotal // len(allCities)
    while True:

        len_prev = len(destinationCities)
        for cityID in allCities:
            if cityID in destinationCities:
                continue
            freeStorage = allCities[cityID]["freeSpaceForResources"][resource_type]
            storage = allCities[cityID]["storageCapacity"]
            if storage < resourceAverage:
                destinationCities[cityID] = freeStorage
                resourceTotal -= storage

        resourceAverage = resourceTotal // (len(allCities) - len(destinationCities))

        if len_prev == len(destinationCities):
            for cityID in allCities:
                if cityID in destinationCities:
                    continue
                if (
                    allCities[cityID]["availableResources"][resource_type]
                    > resourceAverage
                ):
                    originCities[cityID] = (
                        allCities[cityID]["availableResources"][resource_type]
                        - resourceAverage
                    )
                else:
                    destinationCities[cityID] = (
                        resourceAverage
                        - allCities[cityID]["availableResources"][resource_type]
                    )
            break

    originCities = {
        k: v
        for k, v in sorted(originCities.items(), key=lambda item: item[1], reverse=True)
    }  # sort origin cities in descending order
    destinationCities = {
        k: v for k, v in sorted(destinationCities.items(), key=lambda item: item[1])
    }  # sort destination cities in ascending order

    routes = []

    for originCityID in originCities:  # iterate through all origin city ids

        for (
            destinationCityID
        ) in destinationCities:  # iterate through all destination city ids
            if (
                originCities[originCityID] == 0
                or destinationCities[destinationCityID] == 0
            ):
                continue

            if (
                originCities[originCityID] > destinationCities[destinationCityID]
            ):  # if there's more resources above average in the origin city than resources below average in the destination city (origin city needs to have a surplus and destination city needs to have a deficit of resources for a route to be considered)
                toSend = destinationCities[
                    destinationCityID
                ]  # number of resources to send is the number of resources below average in destination city
            else:
                toSend = originCities[
                    originCityID
                ]  # send the amount of resources above average of the current origin city

            if toSend == 0:
                continue

            toSendArr = [0] * len(materials_names)
            toSendArr[resource_type] = toSend
            route = (
                allCities[originCityID],
                allCities[destinationCityID],
                allCities[destinationCityID]["islandId"],
                *toSendArr,
            )
            routes.append(route)

            # ROUTE BLOCK
            if originCities[originCityID] > destinationCities[destinationCityID]:
                originCities[originCityID] -= destinationCities[
                    destinationCityID
                ]  # remove the sent amount from the origin city's surplus
                destinationCities[destinationCityID] = (
                    0  # set the amount of resources below average in destination city to 0
                )
            else:
                destinationCities[destinationCityID] -= originCities[
                    originCityID
                ]  # remove the sent amount from the amount of resources below average in current destination city
                originCities[originCityID] = (
                    0  # set the amount of resources above average in origin city to 0
                )

    return routes


def distribute_unevenly(session, resource_type, cities_ids, cities):
    """
    Parameters
    ----------
    session : ikabot.web.session.Session
    resource_type : int
    """
    total_available_resources_from_all_cities = 0
    origin_cities = {}
    destination_cities = {}
    for destination_city_id in cities_ids:
        is_city_mining_this_resource = (
            cities[destination_city_id]["tradegood"] == resource_type
        )
        if is_city_mining_this_resource:
            html = session.get(city_url + destination_city_id)
            city = getCity(html)
            if resource_type == 1:  # wine
                city["available_amount_of_resource"] = (
                    city["availableResources"][resource_type]
                    - city["wineConsumptionPerHour"]
                    - 1
                )
            else:
                city["available_amount_of_resource"] = city["availableResources"][
                    resource_type
                ]
            if city["available_amount_of_resource"] < 0:
                city["available_amount_of_resource"] = 0
            total_available_resources_from_all_cities += city[
                "available_amount_of_resource"
            ]
            origin_cities[destination_city_id] = city
        else:
            html = session.get(city_url + destination_city_id)
            city = getCity(html)
            city["free_storage_for_resource"] = city["freeSpaceForResources"][
                resource_type
            ]
            if city["free_storage_for_resource"] > 0:
                destination_cities[destination_city_id] = city

    if total_available_resources_from_all_cities <= 0:
        raise ValueError("the cities that produce {} have none to send".format(RESOURCE_KEYS[resource_type]))
    if len(destination_cities) == 0:
        raise ValueError("the cities that do not produce {} have no space for it".format(RESOURCE_KEYS[resource_type]))

    remaining_resources_to_be_sent_to_each_city = (
        total_available_resources_from_all_cities // len(destination_cities)
    )
    free_storage_available_per_city = [
        destination_cities[city]["free_storage_for_resource"]
        for city in destination_cities
    ]
    total_free_storage_available_in_all_cities = sum(free_storage_available_per_city)
    remaining_resources_to_send = min(
        total_available_resources_from_all_cities,
        total_free_storage_available_in_all_cities,
    )
    toSend = {}

    while remaining_resources_to_send > 0:
        len_prev = len(toSend)
        for city_id in destination_cities:
            city = destination_cities[city_id]
            if (
                city_id not in toSend
                and city["free_storage_for_resource"]
                < remaining_resources_to_be_sent_to_each_city
            ):
                toSend[city_id] = city["free_storage_for_resource"]
                remaining_resources_to_send -= city["free_storage_for_resource"]

        if len(toSend) == len_prev:
            for city_id in destination_cities:
                if city_id not in toSend:
                    toSend[city_id] = remaining_resources_to_be_sent_to_each_city
            break

        free_storage_available_per_city = [
            destination_cities[city]["free_storage_for_resource"]
            for city in destination_cities
            if city not in toSend
        ]
        if len(free_storage_available_per_city) == 0:
            break
        total_free_storage_available_in_all_cities = sum(
            free_storage_available_per_city
        )
        remaining_resources_to_send = min(
            remaining_resources_to_send, total_free_storage_available_in_all_cities
        )
        remaining_resources_to_be_sent_to_each_city = (
            remaining_resources_to_send // len(free_storage_available_per_city)
        )

    routes = []
    for destination_city_id in destination_cities:
        destination_city = destination_cities[destination_city_id]
        island_id = destination_city["islandId"]
        missing_resources = toSend[destination_city_id]
        for origin_city_id in origin_cities:
            if missing_resources == 0:
                break

            origin_city = origin_cities[origin_city_id]
            resources_available_in_this_city = origin_city[
                "available_amount_of_resource"
            ]
            for route in routes:
                origin = route[0]
                resource = route[resource_type + 3]
                if origin["id"] == origin_city_id:
                    resources_available_in_this_city -= resource

            send_this_round = min(missing_resources, resources_available_in_this_city)
            available = destination_city["free_storage_for_resource"]
            if available == 0 or send_this_round == 0:
                continue

            if available < send_this_round:
                missing_resources = 0
                send_this_round = available
            else:
                missing_resources -= send_this_round

            toSendArr = [0] * len(materials_names)
            toSendArr[resource_type] = send_this_round
            route = (origin_city, destination_city, island_id, *toSendArr)

            routes.append(route)

    return routes
