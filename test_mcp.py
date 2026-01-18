#!/usr/bin/env python3
"""
Test script voor de WeArePublic MCP server

Voer dit uit om te testen of de server correct werkt voordat je het in Claude Desktop integreert.
"""

import asyncio
import json
import sys
from wearepublic_mcp import fetch_page, parse_events_from_html, parse_event_detail, BASE_URL


async def test_get_events():
    """Test het ophalen van events"""
    print("🧪 Test 1: Events ophalen van homepage...")
    try:
        html = await fetch_page(f"{BASE_URL}/alles")
        events = parse_events_from_html(html)
        
        print(f"✅ {len(events)} events gevonden!")
        if events:
            print("\n📋 Eerste 3 events:")
            for event in events[:3]:
                print(f"  - {event['title']}")
                print(f"    📍 {event['location']}")
                print(f"    📅 {event['date']}")
                print(f"    🔗 {event['url']}\n")
        return True
    except Exception as e:
        print(f"❌ Fout: {e}")
        return False


async def test_event_details():
    """Test het ophalen van event details"""
    print("\n🧪 Test 2: Event details ophalen...")
    try:
        # Haal eerst een event URL op
        html = await fetch_page(f"{BASE_URL}/alles")
        events = parse_events_from_html(html)
        
        if not events:
            print("⚠️  Geen events gevonden om details van op te halen")
            return False
        
        test_event = events[0]
        print(f"📄 Details ophalen voor: {test_event['title']}")
        
        html = await fetch_page(test_event['url'])
        details = parse_event_detail(html, test_event['url'])
        
        print(f"\n✅ Details opgehaald!")
        print(f"  Titel: {details['title']}")
        print(f"  URL: {details['url']}")
        print(f"  Beschrijving: {details['description'][:100]}..." if details['description'] else "  Geen beschrijving")
        print(f"  Metadata: {details['metadata']}")
        return True
    except Exception as e:
        print(f"❌ Fout: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_search():
    """Test zoekfunctionaliteit"""
    print("\n🧪 Test 3: Zoeken naar 'jazz'...")
    try:
        html = await fetch_page(f"{BASE_URL}/alles")
        events = parse_events_from_html(html)
        
        query = "jazz"
        filtered = [e for e in events if query.lower() in f"{e['title']} {e['category']}".lower()]
        
        print(f"✅ {len(filtered)} events gevonden met '{query}'")
        if filtered:
            print("\n🎵 Gevonden events:")
            for event in filtered[:3]:
                print(f"  - {event['title']}")
        return True
    except Exception as e:
        print(f"❌ Fout: {e}")
        return False


async def main():
    """Voer alle tests uit"""
    print("=" * 60)
    print("WeArePublic MCP Server - Test Suite")
    print("=" * 60)
    
    results = []
    
    # Test 1
    results.append(await test_get_events())
    
    # Test 2  
    results.append(await test_event_details())
    
    # Test 3
    results.append(await test_search())
    
    # Resultaten
    print("\n" + "=" * 60)
    print("Test Resultaten")
    print("=" * 60)
    
    passed = sum(results)
    total = len(results)
    
    print(f"✅ {passed}/{total} tests geslaagd")
    
    if passed == total:
        print("\n🎉 Alle tests geslaagd! De MCP server werkt correct.")
        print("\nJe kunt nu de server toevoegen aan je Claude Desktop config.")
        sys.exit(0)
    else:
        print("\n⚠️  Sommige tests zijn mislukt. Check de errors hierboven.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
