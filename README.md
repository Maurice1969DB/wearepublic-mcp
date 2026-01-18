# WeArePublic MCP Server

A Model Context Protocol (MCP) server for retrieving cultural events from WeArePublic.nl and making reservations.

## Features

- **Fetch events** - Browse all cultural events, highlights, and collections
- **Search** - Search events by title, artist, venue, or discipline
- **Login** - Log in with your WeArePublic account
- **Reserve** - Make reservations directly from Claude
- **Waiting list** - Join the waiting list for fully booked events
- **Caching** - Smart caching with 5-minute TTL for fast repeated queries

## Available Tools

### Event Tools

| Tool | Description |
|------|-------------|
| `get_events` | Fetch a list of events (supports pagination up to 500) |
| `get_event_details` | Get detailed info about an event |
| `search_events` | Search for events across all available events |

### Account Tools

| Tool | Description |
|------|-------------|
| `login` | Log in to WeArePublic |
| `logout` | Log out |
| `get_account_status` | Check if you're logged in |

### Reservation Tools

| Tool | Description |
|------|-------------|
| `get_my_reservations` | View your reservations |
| `make_reservation` | Make a reservation |
| `cancel_reservation` | Cancel a reservation |
| `join_waiting_list` | Join the waiting list |

## Installation

### Step 1: Clone the repository

```bash
git clone https://github.com/your-username/wearepublic-mcp.git
cd wearepublic-mcp
```

### Step 2: Create virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Step 3: Configure Claude Desktop

Add the following configuration to your Claude Desktop config file:

**MacOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

#### Basic configuration

```json
{
  "mcpServers": {
    "wearepublic": {
      "command": "/full/path/to/.venv/bin/python",
      "args": ["/full/path/to/wearepublic_mcp.py"],
      "env": {
        "WEAREPUBLIC_API_KEY": "your-api-key"
      }
    }
  }
}
```

#### With credentials (recommended)

```json
{
  "mcpServers": {
    "wearepublic": {
      "command": "/full/path/to/.venv/bin/python",
      "args": ["/full/path/to/wearepublic_mcp.py"],
      "env": {
        "WEAREPUBLIC_API_KEY": "your-api-key",
        "WEAREPUBLIC_EMAIL": "your@email.com",
        "WEAREPUBLIC_PASSWORD": "yourpassword"
      }
    }
  }
}
```

> **Note:** The API key is required. Email/password are optional for auto-login.

### Step 4: Restart Claude Desktop

Restart Claude Desktop to load the MCP server.

## Usage

### Browsing events

```
What cultural events are coming up?
```

```
Show me the highlighted events
```

```
What's playing during IFFR?
```

### Searching

```
Search for jazz concerts in Amsterdam
```

```
Are there any theater performances this week?
```

```
What dance events are there in Rotterdam?
```

### Login and reservations

```
Log in to WeArePublic with email xxx@xxx.com and password yyy
```

```
Show my reservations
```

```
Reserve the concert by [artist] on [date]
```

```
Put me on the waiting list for [event]
```

```
Cancel my reservation for [event]
```

## Tools Reference

### get_events

Fetch a list of events.

**Parameters:**
- `page` (string, optional): Which page
  - `"alles"` - All events (default)
  - `"highlights"` - Featured events
  - `"/collectie/iffr"` - Specific collection
- `limit` (integer, optional): Maximum number of events (default: 20, max: 500)

### get_event_details

Get detailed information about an event. Includes reservation-related fields like `waiting_list_enabled`, `free_for_members`, etc.

**Parameters:**
- `event_uri` (string, required): Event URI or URL

**Example:**
```json
{
  "event_uri": "great-catch/213043"
}
```

### search_events

Search for events across all available events.

**Parameters:**
- `query` (string, required): Search term
- `discipline` (string, optional): Filter by category
  - `"Muziek"`, `"Theater"`, `"Dans"`, `"Film"`, `"Beeldende Kunst"`, `"Performance"`
- `city` (string, optional): Filter by city

### login

Log in to WeArePublic.

**Parameters:**
- `email` (string, optional): Your email (or via env var)
- `password` (string, optional): Your password (or via env var)

### get_my_reservations

Fetch your reservations. Requires login.

### make_reservation

Make a reservation. Requires login.

**Parameters:**
- `event_id` (integer, required): The event ID
- `use_extra_capacity` (boolean, optional): Use extra capacity for a fee

### cancel_reservation

Cancel a reservation. Requires login.

**Parameters:**
- `reservation_id` (integer, required): The reservation ID

### join_waiting_list

Join the waiting list. Requires login.

**Parameters:**
- `event_id` (integer, required): The event ID

## Technical Details

The MCP server uses:

1. **WeArePublic REST API** - For event data, authentication, and reservations via `wapi.wearepublic.nl`
2. **Nuxt.js Payload API** - For detailed event data via `_payload.json` endpoints
3. **JWT Authentication** - Secure token-based login
4. **Smart Caching** - 5-minute TTL cache to reduce API calls

### Session Persistence

After logging in, your session is saved in `~/.wearepublic_session.json` so you don't have to log in every time. The session expires after 1 hour.

### Event Data

Each event contains:
- `id`, `title`, `uri`, `url`
- `start_date`, `end_date`
- `artists`, `disciplines`
- `venue`, `address`, `city`
- `is_premium`, `is_fully_booked`, `is_soldout`

Via `get_event_details` (only):
- `free_for_members`, `can_reserve_free`, `can_reserve_paid`
- `waiting_list_enabled`, `has_extra_capacity`
- `ticket_price_regular`, `ticket_price_members`
- And more...

## Troubleshooting

**MCP server not loading:**
- Check if the path in the config is correct and absolute
- Use the path to the Python executable in your virtual environment
- Fully restart Claude Desktop (Cmd+Q / Alt+F4)

**Login failed:**
- Check your email and password
- Verify you have an active WeArePublic membership

**Reservation failed:**
- Check if the event is still available (`can_reserve_free` or `can_reserve_paid`)
- Some events require payment or are fully booked
- Try the waiting list if the event is full

**"Not logged in" error:**
- Use the `login` tool first
- Or configure environment variables for auto-login

## Dependencies

- Python 3.10+
- httpx >= 0.27.0
- mcp >= 1.0.0

## Privacy & Security

- Your credentials are only stored locally
- The session file (`~/.wearepublic_session.json`) contains your JWT token
- Remove this file to log out: `rm ~/.wearepublic_session.json`

## License

This is a community project and is not officially affiliated with WeArePublic.nl.

## Contact

For questions or suggestions, open an issue on GitHub.
