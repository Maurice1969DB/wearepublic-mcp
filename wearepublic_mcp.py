#!/usr/bin/env python3
"""
WeArePublic MCP Server

Een MCP server voor het ophalen van culturele evenementen van WeArePublic.nl.
Maakt gebruik van de interne Nuxt.js _payload.json API voor betrouwbare data.
Ondersteunt ook inloggen en reserveren voor leden.

Configuratie via environment variables:
- WEAREPUBLIC_EMAIL: Je WeArePublic email
- WEAREPUBLIC_PASSWORD: Je WeArePublic wachtwoord
"""

import asyncio
import json
import os
import sys
from datetime import datetime, timedelta
from typing import Any
from pathlib import Path

# Debug output
print("Starting WeArePublic MCP Server...", file=sys.stderr)

try:
    import httpx
    print("✓ httpx imported", file=sys.stderr)
except ImportError as e:
    print(f"ERROR: Failed to import httpx: {e}", file=sys.stderr)
    print("Install with: pip install httpx", file=sys.stderr)
    sys.exit(1)

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    print("✓ MCP imported", file=sys.stderr)
except ImportError as e:
    print(f"ERROR: Failed to import mcp: {e}", file=sys.stderr)
    print("Install with: pip install mcp", file=sys.stderr)
    sys.exit(1)

# Server initialisatie
print("Initializing server...", file=sys.stderr)
app = Server("wearepublic")
print("✓ Server initialized", file=sys.stderr)

# URLs en API configuratie
BASE_URL = "https://www.wearepublic.nl"
API_BASE_URL = "https://wapi.wearepublic.nl"
API_KEY = "YDQ-Ep-Jy6gvLiKa4yUjC!ZUaCJCssu7sd@HQpBF!muTeU_P-HvigpL!-anTaV6y"

# Session state (in-memory)
class Session:
    def __init__(self):
        self.token: str | None = None
        self.refresh_token: str | None = None
        self.token_expires: datetime | None = None
        self.user: dict | None = None

    def is_logged_in(self) -> bool:
        if not self.token:
            return False
        if self.token_expires and datetime.now() > self.token_expires:
            return False
        return True

    def clear(self):
        self.token = None
        self.refresh_token = None
        self.token_expires = None
        self.user = None

session = Session()


# Events cache (in-memory met TTL)
class EventsCache:
    def __init__(self, ttl_seconds: int = 300):  # 5 minuten default
        self.ttl = timedelta(seconds=ttl_seconds)
        self.events: list[dict] = []
        self.meta: dict = {}
        self.last_fetch: datetime | None = None
        self.fetch_limit: int = 0

    def is_valid(self, requested_limit: int) -> bool:
        """Check of cache geldig is voor het gevraagde aantal events."""
        if not self.last_fetch:
            return False
        if datetime.now() - self.last_fetch > self.ttl:
            return False
        # Cache is ook ongeldig als we meer events nodig hebben dan gecached
        if requested_limit > len(self.events) and len(self.events) < self.meta.get("total", 0):
            return False
        return True

    def get(self, limit: int) -> tuple[list[dict], dict]:
        """Haal events uit cache."""
        return self.events[:limit], self.meta

    def set(self, events: list[dict], meta: dict, limit: int):
        """Sla events op in cache."""
        self.events = events
        self.meta = meta
        self.fetch_limit = limit
        self.last_fetch = datetime.now()
        print(f"✓ Cache bijgewerkt: {len(events)} events (TTL: {self.ttl.seconds}s)", file=sys.stderr)

    def clear(self):
        """Wis de cache."""
        self.events = []
        self.meta = {}
        self.last_fetch = None
        self.fetch_limit = 0


events_cache = EventsCache(ttl_seconds=300)  # 5 minuten cache


# Token persistence file (optional, for convenience)
TOKEN_FILE = Path.home() / ".wearepublic_session.json"


def save_session():
    """Save session to file for persistence across restarts."""
    try:
        data = {
            "token": session.token,
            "refresh_token": session.refresh_token,
            "token_expires": session.token_expires.isoformat() if session.token_expires else None,
            "user": session.user
        }
        TOKEN_FILE.write_text(json.dumps(data))
        print("✓ Session saved", file=sys.stderr)
    except Exception as e:
        print(f"Warning: Could not save session: {e}", file=sys.stderr)


def load_session():
    """Load session from file if available."""
    try:
        if TOKEN_FILE.exists():
            data = json.loads(TOKEN_FILE.read_text())
            session.token = data.get("token")
            session.refresh_token = data.get("refresh_token")
            if data.get("token_expires"):
                session.token_expires = datetime.fromisoformat(data["token_expires"])
            session.user = data.get("user")
            if session.is_logged_in():
                print("✓ Session restored from file", file=sys.stderr)
            else:
                session.clear()
    except Exception as e:
        print(f"Warning: Could not load session: {e}", file=sys.stderr)


# Load any existing session on startup
load_session()


def resolve_nuxt_payload(data: list, val: Any, depth: int = 0) -> Any:
    """
    Resolve references in Nuxt.js payload format.
    Nuxt uses an array-based reference system where integers point to other indices.
    """
    if depth > 8:
        return val
    if isinstance(val, int) and 2 < val < len(data):
        resolved = data[val]
        return resolve_nuxt_payload(data, resolved, depth + 1)
    elif isinstance(val, dict):
        return {k: resolve_nuxt_payload(data, v, depth + 1) for k, v in val.items()}
    elif isinstance(val, list):
        return [resolve_nuxt_payload(data, item, depth + 1) for item in val]
    return val


def extract_events_from_payload(payload: list) -> list[dict]:
    """Extract and resolve event objects from Nuxt payload."""
    events = []
    for item in payload:
        if isinstance(item, dict):
            keys = set(item.keys())
            # Event objects have these characteristic fields
            if 'title' in keys and 'start_date' in keys and 'venue' in keys and 'uri' in keys:
                resolved = resolve_nuxt_payload(payload, item)
                events.append(resolved)
    return events


def extract_event_detail_from_payload(payload: list) -> dict | None:
    """Extract detailed event info from a detail page payload."""
    for item in payload:
        if isinstance(item, dict):
            keys = set(item.keys())
            # Detail pages have oneLiner, description, ticketPrice fields
            if 'oneLiner' in keys or 'description' in keys or 'ticketPriceRegular' in keys:
                if 'title' in keys and 'uri' in keys:
                    return resolve_nuxt_payload(payload, item)
    return None


def format_event_summary(event: dict, include_reservation_fields: bool = False) -> dict:
    """Format an event for summary display.

    Args:
        event: The event data dict
        include_reservation_fields: If True, include reservation-related fields.
            Only set to True when data comes from detail API/payload, not list API.
    """
    # Extract city name (can be nested)
    city = ""
    venue = event.get("venue", {})
    if isinstance(venue, dict):
        city_data = venue.get("city", {})
        if isinstance(city_data, dict):
            city = city_data.get("name", "")
        elif isinstance(city_data, str):
            city = city_data

    # Extract artist names
    artists = []
    for artist in event.get("artists", []):
        if isinstance(artist, dict) and "name" in artist:
            artists.append(artist["name"])

    # Extract discipline names
    disciplines = []
    for disc in event.get("disciplines", []):
        if isinstance(disc, dict) and "name" in disc:
            disciplines.append(disc["name"])

    # Get image URL
    image = ""
    featured = event.get("featuredImage", {})
    if isinstance(featured, dict):
        image = featured.get("url_list_md", "") or featured.get("url_box_md", "")

    result = {
        "id": event.get("id"),
        "title": event.get("title", ""),
        "uri": event.get("uri", ""),
        "url": f"{BASE_URL}/programma/{event.get('uri', '')}",
        "start_date": event.get("start_date"),
        "end_date": event.get("end_date"),
        "artists": artists,
        "disciplines": disciplines,
        "venue": venue.get("name", "") if isinstance(venue, dict) else "",
        "address": venue.get("address", "") if isinstance(venue, dict) else "",
        "city": city,
        "image": image,
        # These fields are available in both list and detail API
        "is_premium": event.get("isPremium", False),
        "is_fully_booked": event.get("isFullyBooked", False),
        "is_soldout": event.get("isSoldout", False),
        "is_cancelled": event.get("isCancelled", False),
    }

    # These fields are ONLY available in detail API/payload, not in list API
    # Only include them when we have reliable data
    if include_reservation_fields:
        result.update({
            "free_for_members": event.get("freeForMembers", False),
            "can_reserve_free": event.get("canMakeFreeReservation", False),
            "can_reserve_paid": event.get("canMakePaidReservation", False),
            "has_extra_capacity": event.get("hasExtraCapacity", False),
            "waiting_list_enabled": event.get("waitingListEnabled", False),
        })

    return result


def format_event_detail(event: dict) -> dict:
    """Format an event with full details."""
    # Include reservation fields since detail data has them
    summary = format_event_summary(event, include_reservation_fields=True)

    # Add detail fields
    curator = event.get("curator", {})
    summary.update({
        "one_liner": event.get("oneLiner", ""),
        "description": event.get("description", ""),
        "curator": curator.get("name", "") if isinstance(curator, dict) else "",
        "curator_title": curator.get("sub_title", "") if isinstance(curator, dict) else "",
        "trailer_url": event.get("trailerUrl"),
        "ticket_price_regular": event.get("ticketPriceRegular"),
        "ticket_price_members": event.get("ticketPriceMembers"),
        "ticket_price_premium": event.get("ticketPricePremium"),
        "ticket_price_extra_capacity": event.get("ticketPriceExtraCapacity"),
        "reservation_type": event.get("reservationType"),
    })

    return summary


async def fetch_payload(url: str) -> list:
    """Fetch and parse a Nuxt.js _payload.json endpoint."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient() as client:
        response = await client.get(url, headers=headers, follow_redirects=True, timeout=30.0)
        response.raise_for_status()
        return response.json()


async def api_request(
    method: str,
    endpoint: str,
    data: dict | None = None,
    params: dict | None = None,
    require_auth: bool = False
) -> dict:
    """Make a request to the WeArePublic API."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "x-api-key": API_KEY,
        "Origin": "https://www.wearepublic.nl",
    }

    if require_auth:
        if not session.is_logged_in():
            raise Exception("Niet ingelogd. Gebruik eerst de 'login' tool.")
        headers["Authorization"] = f"Bearer {session.token}"

    url = f"{API_BASE_URL}{endpoint}"

    async with httpx.AsyncClient() as client:
        if method == "GET":
            response = await client.get(url, headers=headers, params=params, timeout=30.0)
        elif method == "POST":
            response = await client.post(url, headers=headers, json=data, timeout=30.0)
        elif method == "PUT":
            response = await client.put(url, headers=headers, json=data, timeout=30.0)
        elif method == "DELETE":
            response = await client.delete(url, headers=headers, timeout=30.0)
        else:
            raise ValueError(f"Unknown method: {method}")

        # Handle response
        if response.status_code == 204:
            return {"success": True}

        try:
            return response.json()
        except:
            if response.is_success:
                return {"success": True, "raw": response.text}
            raise Exception(f"API error: {response.status_code} - {response.text}")


async def fetch_all_events(limit: int = 100, force_refresh: bool = False) -> tuple[list[dict], dict]:
    """
    Haal events op via de directe API met paginering en caching.

    Args:
        limit: Maximum aantal events om op te halen
        force_refresh: Negeer cache en haal opnieuw op

    Returns:
        Tuple van (events list, meta info)
    """
    # Check cache eerst
    if not force_refresh and events_cache.is_valid(limit):
        cached_events, cached_meta = events_cache.get(limit)
        cached_meta = dict(cached_meta)  # Copy to avoid mutation
        cached_meta["from_cache"] = True
        print(f"✓ Cache hit: {len(cached_events)} events", file=sys.stderr)
        return cached_events, cached_meta

    # Cache miss of force refresh - haal op van API
    print(f"→ Fetching events from API (limit={limit})...", file=sys.stderr)
    all_events = []
    page = 1
    per_page = 50  # API maximum per request
    meta = {}

    while len(all_events) < limit:
        result = await api_request(
            "GET",
            "/v2.0/events",
            params={"page": page, "perPage": per_page}
        )

        events = result.get("events", [])
        meta = result.get("meta", {})

        if not events:
            break

        all_events.extend(events)

        # Check if we've reached the last page
        last_page = meta.get("lastPage", 1)
        if page >= last_page:
            break

        page += 1

    # Trim to requested limit
    all_events = all_events[:limit]

    result_meta = {
        "total": meta.get("total", len(all_events)),
        "fetched": len(all_events),
        "pages_fetched": page,
        "from_cache": False
    }

    # Sla op in cache
    events_cache.set(all_events, result_meta, limit)

    return all_events, result_meta


async def do_login(email: str, password: str) -> dict:
    """Perform login and store session."""
    result = await api_request("POST", "/v1.0/auth/jwt", {
        "email": email,
        "password": password
    })

    if "token" in result:
        session.token = result["token"]
        session.refresh_token = result.get("refresh_token")
        session.token_expires = datetime.now() + timedelta(hours=1)

        # Fetch user info
        try:
            user_info = await api_request("GET", "/v2.0/user/me", require_auth=True)
            session.user = user_info
        except:
            pass

        save_session()
        return {"success": True, "user": session.user}
    else:
        return {"success": False, "error": result.get("message", "Login failed")}


async def do_logout() -> dict:
    """Logout and clear session."""
    if session.is_logged_in():
        try:
            await api_request("DELETE", "/v1.0/auth/jwt", require_auth=True)
        except:
            pass

    session.clear()
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()

    return {"success": True, "message": "Uitgelogd"}


@app.list_tools()
async def list_tools() -> list[Tool]:
    """Lijst van beschikbare tools"""
    return [
        # === Event tools ===
        Tool(
            name="get_events",
            description="""Haal events op van WeArePublic.nl.

            Beschikbare pagina's:
            - 'alles': Alle aankomende events (standaard) - ondersteunt paginering
            - 'highlights': Uitgelichte events
            - Een specifieke collectie URL zoals '/collectie/iffr'

            Voor 'alles' kun je tot honderden events ophalen via de limit parameter.
            Retourneert events met titel, datum, locatie, en basis-status (vol/uitverkocht).

            Let op: Voor reserverings-details (wachtlijst, gratis voor leden, etc.)
            gebruik get_event_details.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "page": {
                        "type": "string",
                        "description": "Welke pagina: 'alles', 'highlights', of specifieke URL",
                        "default": "alles"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum aantal events (standaard 20, max 500 voor 'alles')",
                        "default": 20
                    }
                }
            }
        ),
        Tool(
            name="get_event_details",
            description="""Haal gedetailleerde informatie op over een specifiek event.

            Geeft volledige details inclusief beschrijving, prijzen, en of je kunt reserveren.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "event_uri": {
                        "type": "string",
                        "description": "Event URI (bijv. 'great-catch/213043') of volledige URL"
                    }
                },
                "required": ["event_uri"]
            }
        ),
        Tool(
            name="search_events",
            description="""Zoek naar events op basis van zoektermen.

            Doorzoekt ALLE beschikbare events (tot 500) op titels, artiesten, locaties en disciplines.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Zoekterm (bijv. 'jazz', 'Concertgebouw', 'ballet')"
                    },
                    "discipline": {
                        "type": "string",
                        "description": "Filter op discipline/categorie",
                        "enum": ["", "Muziek", "Theater", "Dans", "Film", "Beeldende Kunst", "Performance"]
                    },
                    "city": {
                        "type": "string",
                        "description": "Filter op stad (bijv. 'Amsterdam', 'Rotterdam')"
                    }
                },
                "required": ["query"]
            }
        ),

        # === Account tools ===
        Tool(
            name="login",
            description="""Log in bij WeArePublic met je email en wachtwoord.

            Na inloggen kun je je reserveringen bekijken en nieuwe reserveringen maken.

            Je kunt ook environment variables gebruiken:
            - WEAREPUBLIC_EMAIL
            - WEAREPUBLIC_PASSWORD

            Als je geen credentials opgeeft, worden de environment variables gebruikt.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "email": {
                        "type": "string",
                        "description": "Je WeArePublic email (optioneel als env var is gezet)"
                    },
                    "password": {
                        "type": "string",
                        "description": "Je WeArePublic wachtwoord (optioneel als env var is gezet)"
                    }
                }
            }
        ),
        Tool(
            name="logout",
            description="""Log uit bij WeArePublic.""",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="get_account_status",
            description="""Check of je bent ingelogd en toon account info.""",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),

        # === Reservation tools ===
        Tool(
            name="get_my_reservations",
            description="""Haal je reserveringen op. Vereist dat je bent ingelogd.

            Toont al je aankomende en afgelopen reserveringen.""",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="make_reservation",
            description="""Maak een reservering voor een event. Vereist dat je bent ingelogd.

            Je hebt het event_id nodig (te vinden via get_event_details).

            Let op:
            - Sommige events zijn gratis voor leden (free_for_members: true)
            - Sommige events vereisen betaling (check ticket_price_members)
            - Sommige events zijn vol maar hebben extra capaciteit tegen betaling""",
            inputSchema={
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "integer",
                        "description": "Het event ID (bijv. 213043)"
                    },
                    "use_extra_capacity": {
                        "type": "boolean",
                        "description": "Gebruik extra capaciteit (tegen betaling) als event vol is",
                        "default": False
                    }
                },
                "required": ["event_id"]
            }
        ),
        Tool(
            name="cancel_reservation",
            description="""Annuleer een reservering. Vereist dat je bent ingelogd.

            Je hebt het reservering_id nodig (te vinden via get_my_reservations).""",
            inputSchema={
                "type": "object",
                "properties": {
                    "reservation_id": {
                        "type": "integer",
                        "description": "Het reservering ID"
                    }
                },
                "required": ["reservation_id"]
            }
        ),
        Tool(
            name="join_waiting_list",
            description="""Zet jezelf op de wachtlijst voor een vol event. Vereist dat je bent ingelogd.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "integer",
                        "description": "Het event ID"
                    }
                },
                "required": ["event_id"]
            }
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Tool calls afhandelen"""

    # === Event tools ===
    if name == "get_events":
        page = arguments.get("page", "alles")
        limit = arguments.get("limit", 20)

        try:
            # Voor speciale pagina's (highlights, collecties), gebruik de payload
            if page not in ["alles", "all"]:
                if page.startswith("/"):
                    path = page.lstrip("/")
                elif page.startswith("http"):
                    path = page.replace(BASE_URL, "").lstrip("/")
                else:
                    path = page

                url = f"{BASE_URL}/{path}/_payload.json"
                payload = await fetch_payload(url)
                events = extract_events_from_payload(payload)
                formatted = [format_event_summary(e) for e in events[:limit]]

                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "source": "WeArePublic.nl",
                        "page": page,
                        "count": len(formatted),
                        "events": formatted
                    }, indent=2, ensure_ascii=False)
                )]

            # Voor 'alles', gebruik de directe API met paginering
            events, meta = await fetch_all_events(limit=limit)
            formatted = [format_event_summary(e) for e in events]

            return [TextContent(
                type="text",
                text=json.dumps({
                    "source": "WeArePublic.nl",
                    "page": "alles",
                    "count": len(formatted),
                    "total_available": meta.get("total", 0),
                    "events": formatted
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "get_event_details":
        event_uri = arguments["event_uri"]

        if event_uri.startswith("http"):
            event_uri = event_uri.replace(BASE_URL, "").lstrip("/")
            if event_uri.startswith("programma/"):
                event_uri = event_uri[10:]

        url = f"{BASE_URL}/programma/{event_uri}/_payload.json"

        try:
            payload = await fetch_payload(url)
            event = extract_event_detail_from_payload(payload)

            if not event:
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": "Event niet gevonden", "uri": event_uri})
                )]

            formatted = format_event_detail(event)

            return [TextContent(
                type="text",
                text=json.dumps({
                    "source": "WeArePublic.nl",
                    "event": formatted
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e), "url": url}, indent=2)
            )]

    elif name == "search_events":
        query = arguments["query"].lower()
        discipline_filter = arguments.get("discipline", "")
        city_filter = arguments.get("city", "").lower()

        try:
            # Haal alle events op via de API (max 500 voor zoeken)
            events, meta = await fetch_all_events(limit=500)

            filtered = []
            for event in events:
                formatted = format_event_summary(event)
                searchable = " ".join([
                    formatted["title"],
                    " ".join(formatted["artists"]),
                    formatted["venue"],
                    formatted["city"],
                    " ".join(formatted["disciplines"])
                ]).lower()

                if query not in searchable:
                    continue
                if discipline_filter and discipline_filter not in formatted["disciplines"]:
                    continue
                if city_filter and city_filter not in formatted["city"].lower():
                    continue

                filtered.append(formatted)

            return [TextContent(
                type="text",
                text=json.dumps({
                    "source": "WeArePublic.nl",
                    "query": arguments["query"],
                    "filters": {
                        "discipline": discipline_filter or None,
                        "city": city_filter or None
                    },
                    "count": len(filtered),
                    "total_searched": meta.get("fetched", 0),
                    "events": filtered
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as ex:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(ex)}, indent=2)
            )]

    # === Account tools ===
    elif name == "login":
        email = arguments.get("email") or os.environ.get("WEAREPUBLIC_EMAIL")
        password = arguments.get("password") or os.environ.get("WEAREPUBLIC_PASSWORD")

        if not email or not password:
            return [TextContent(
                type="text",
                text=json.dumps({
                    "error": "Email en wachtwoord zijn vereist",
                    "hint": "Geef email/password mee of zet WEAREPUBLIC_EMAIL en WEAREPUBLIC_PASSWORD environment variables"
                }, indent=2)
            )]

        try:
            result = await do_login(email, password)
            if result.get("success"):
                user = result.get("user", {})
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": True,
                        "message": "Succesvol ingelogd!",
                        "user": {
                            "name": user.get("name", ""),
                            "email": user.get("email", email),
                        }
                    }, indent=2, ensure_ascii=False)
                )]
            else:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": result.get("error", "Login mislukt")
                    }, indent=2)
                )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "logout":
        try:
            result = await do_logout()
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "get_account_status":
        if session.is_logged_in():
            user = session.user or {}
            return [TextContent(
                type="text",
                text=json.dumps({
                    "logged_in": True,
                    "user": {
                        "name": user.get("name", ""),
                        "email": user.get("email", ""),
                    },
                    "session_expires": session.token_expires.isoformat() if session.token_expires else None
                }, indent=2, ensure_ascii=False)
            )]
        else:
            return [TextContent(
                type="text",
                text=json.dumps({
                    "logged_in": False,
                    "hint": "Gebruik de 'login' tool om in te loggen"
                }, indent=2)
            )]

    # === Reservation tools ===
    elif name == "get_my_reservations":
        if not session.is_logged_in():
            return [TextContent(
                type="text",
                text=json.dumps({
                    "error": "Niet ingelogd",
                    "hint": "Gebruik eerst de 'login' tool"
                }, indent=2)
            )]

        try:
            result = await api_request("GET", "/v2.0/user/me/reservations", require_auth=True)

            # Format reservations
            reservations = []
            for res in result.get("data", result) if isinstance(result, dict) else result:
                if isinstance(res, dict):
                    reservations.append({
                        "id": res.get("id"),
                        "event_id": res.get("event_id"),
                        "event_title": res.get("event", {}).get("title") if isinstance(res.get("event"), dict) else None,
                        "event_date": res.get("event_date"),
                        "status": res.get("status"),
                        "created_at": res.get("created_at"),
                    })

            return [TextContent(
                type="text",
                text=json.dumps({
                    "count": len(reservations),
                    "reservations": reservations
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "make_reservation":
        if not session.is_logged_in():
            return [TextContent(
                type="text",
                text=json.dumps({
                    "error": "Niet ingelogd",
                    "hint": "Gebruik eerst de 'login' tool"
                }, indent=2)
            )]

        event_id = arguments["event_id"]
        use_extra_capacity = arguments.get("use_extra_capacity", False)

        try:
            # Make reservation
            data = {
                "event_id": event_id,
            }
            if use_extra_capacity:
                data["extra_capacity"] = True

            result = await api_request(
                "POST",
                "/v2.0/user/me/reservations",
                data=data,
                require_auth=True
            )

            if result.get("id") or result.get("success"):
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": True,
                        "message": "Reservering gemaakt!",
                        "reservation": result
                    }, indent=2, ensure_ascii=False)
                )]
            else:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": result.get("message", "Reservering mislukt"),
                        "details": result
                    }, indent=2, ensure_ascii=False)
                )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "cancel_reservation":
        if not session.is_logged_in():
            return [TextContent(
                type="text",
                text=json.dumps({
                    "error": "Niet ingelogd",
                    "hint": "Gebruik eerst de 'login' tool"
                }, indent=2)
            )]

        reservation_id = arguments["reservation_id"]

        try:
            result = await api_request(
                "DELETE",
                f"/v2.0/user/me/reservations/{reservation_id}",
                require_auth=True
            )

            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "message": f"Reservering {reservation_id} geannuleerd"
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    elif name == "join_waiting_list":
        if not session.is_logged_in():
            return [TextContent(
                type="text",
                text=json.dumps({
                    "error": "Niet ingelogd",
                    "hint": "Gebruik eerst de 'login' tool"
                }, indent=2)
            )]

        event_id = arguments["event_id"]

        try:
            result = await api_request(
                "POST",
                f"/v2.0/user/me/reservations",
                data={
                    "event_id": event_id,
                    "waiting_list": True
                },
                require_auth=True
            )

            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "message": f"Je staat nu op de wachtlijst voor event {event_id}",
                    "details": result
                }, indent=2, ensure_ascii=False)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]

    else:
        raise ValueError(f"Onbekende tool: {name}")


async def main():
    """Start de MCP server"""
    print("Starting main()...", file=sys.stderr)
    try:
        async with stdio_server() as (read_stream, write_stream):
            print("✓ stdio_server started", file=sys.stderr)
            await app.run(
                read_stream,
                write_stream,
                app.create_initialization_options()
            )
    except Exception as e:
        print(f"ERROR in main(): {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        raise


if __name__ == "__main__":
    print("Running server...", file=sys.stderr)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Server stopped by user", file=sys.stderr)
    except Exception as e:
        print(f"FATAL ERROR: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
