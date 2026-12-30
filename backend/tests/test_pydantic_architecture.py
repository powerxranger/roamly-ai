"""Unit tests verifying zero-regex, schema-driven Pydantic architecture."""

import unittest
from src.models.trip import (
    Intent,
    TransitInfo,
    TransitOption,
    Weather,
)
from src.utils.plan_builder import build_trip_plan


class TestPydanticArchitecture(unittest.TestCase):
    def test_intent_validation(self):
        data = {
            "intent_type": "new_trip",
            "destination": "Kyoto & Tokyo, Japan",
            "primary_city": "Kyoto",
            "duration_days": 7,
            "needs_flights": True,
            "needs_hotels": True,
            "needs_weather": True,
            "needs_itinerary": True,
            "refinement_summary": "",
        }
        intent = Intent(**data)
        self.assertEqual(intent.intent_type, "new_trip")
        self.assertEqual(intent.destination, "Kyoto & Tokyo, Japan")
        self.assertEqual(intent.primary_city, "Kyoto")
        self.assertEqual(intent.duration_days, 7)
        self.assertTrue(intent.needs_flights)
        self.assertTrue(intent.needs_hotels)
        self.assertTrue(intent.needs_weather)
        self.assertTrue(intent.needs_itinerary)

    def test_intent_unspecified_duration(self):
        data = {
            "intent_type": "new_trip",
            "destination": "Amsterdam",
            "primary_city": "Amsterdam",
            "needs_itinerary": True,
        }
        intent = Intent(**data)
        self.assertIsNone(intent.duration_days)
        self.assertEqual(intent.destination, "Amsterdam")

    def test_build_trip_plan_zero_regex(self):
        flight_data = {
            "duration": "12 hours",
            "fare_range": "₹75,000 - ₹95,000",
            "airlines": ["ANA", "JAL"],
            "airports": ["HND", "NRT"],
            "season_tips": "Book 6 weeks ahead",
            "summary": "Great direct flight options available.",
        }
        hotel_data = [
            {
                "name": "The Ritz-Carlton Kyoto",
                "tier": "Luxury",
                "price_range": "₹65,000/night",
                "location": "Kamigyo Ward",
                "amenities": ["Spa", "Michelin Dining"],
                "description": "Riverside hotel.",
            }
        ]
        itinerary_data = [
            {
                "day_number": 1,
                "title": "Arrival in Kyoto",
                "morning": "Flight arrival and check-in",
                "afternoon": "Stroll Gion district",
                "evening": "Welcome Kaiseki dinner",
                "highlights": ["Gion", "Kaiseki"],
            }
        ]
        weather_data = {
            "current_conditions": "Clear, 60% humidity",
            "temperature": "22°C",
            "forecast_summary": "Mild autumn weather expected.",
            "packing_list": ["Comfortable shoes", "Light jacket"],
        }

        plan_dict = build_trip_plan(
            destination="Kyoto, Japan",
            overview_summary="Complete travel plan for Kyoto.",
            estimated_budget="₹3,20,000 - ₹4,50,000",
            recommendations=["Book temple passes early"],
            flight_data=flight_data,
            hotel_data=hotel_data,
            itinerary_data=itinerary_data,
            weather_data=weather_data,
            duration_days=5,
        )

        self.assertEqual(plan_dict["destination_title"], "Kyoto, Japan")
        self.assertEqual(len(plan_dict["hotels"]), 1)
        self.assertEqual(plan_dict["hotels"][0]["name"], "The Ritz-Carlton Kyoto")
        self.assertEqual(plan_dict["hotels"][0]["price_range"], "₹65,000/night")
        self.assertEqual(len(plan_dict["itinerary_days"]), 1)
        self.assertEqual(plan_dict["itinerary_days"][0]["day_number"], 1)
        self.assertEqual(plan_dict["weather"]["temperature"], "22°C")
        self.assertEqual(plan_dict["flights"]["airlines"], ["ANA", "JAL"])
        self.assertEqual(plan_dict["flights"]["fare_range"], "₹75,000 - ₹95,000")

    def test_build_trip_plan_preserves_travel_dates_for_booking_links(self):
        plan_dict = build_trip_plan(
            destination="Kyoto, Japan",
            origin="Delhi",
            travel_dates="Nov 12 to 16, 2027",
            overview_summary="Kyoto in autumn.",
        )

        self.assertEqual(plan_dict["travel_dates"], "Nov 12 to 16, 2027")
        self.assertEqual(plan_dict["origin"], "Delhi")
        self.assertEqual(plan_dict["destination_title"], "Kyoto, Japan")

    def test_multimodal_flight_info_assembly(self):
        flight_data = {
            "origin": "Rishikesh",
            "destination": "Hampi",
            "route_type": "Multi-modal (Road/Rail + Flight)",
            "departure_airport": "Dehradun Jolly Grant Airport (DED)",
            "origin_to_airport_transit": "Taxi from Rishikesh to Dehradun Airport (~35 km, 45 mins)",
            "arrival_airport": "Hubli Airport (HBX)",
            "airport_to_destination_transit": "Cab or train from Hubli to Hampi (~140 km, 3 hours)",
            "duration": "4h 30m with 1 stop",
            "fare_range": "₹9,000 - ₹15,000",
            "airlines": ["IndiGo"],
            "airports": ["DED", "HBX"],
            "season_tips": "Book cabs in advance",
            "summary": "Multi-modal route combining road transfers and connecting flights.",
        }

        plan_dict = build_trip_plan(
            destination="Hampi",
            origin="Rishikesh",
            overview_summary="Multi-modal travel from Rishikesh to Hampi.",
            estimated_budget="₹35,000 - ₹50,000",
            recommendations=["Reserve local transfers early"],
            flight_data=flight_data,
        )

        flights = plan_dict["flights"]
        self.assertEqual(flights["route_type"], "Multi-modal (Road/Rail + Flight)")
        self.assertEqual(flights["departure_airport"], "Dehradun Jolly Grant Airport (DED)")
        self.assertEqual(flights["origin_to_airport_transit"], "Taxi from Rishikesh to Dehradun Airport (~35 km, 45 mins)")
        self.assertEqual(flights["arrival_airport"], "Hubli Airport (HBX)")
        self.assertEqual(flights["airport_to_destination_transit"], "Cab or train from Hubli to Hampi (~140 km, 3 hours)")

    def test_regional_transit_train_and_road_comparison(self):
        flight_data = {
            "origin": "Delhi",
            "destination": "Jaipur",
            "route_type": "Short Regional Route",
            "primary_mode": "Train",
            "mode_recommendation": "Vande Bharat Express is recommended over flights for this 270 km trip because center-to-center travel takes under 4 hours without airport security delays.",
            "duration": None,
            "fare_range": None,
            "airlines": [],
            "airports": [],
            "train_option": {
                "mode": "Train",
                "duration": "3h 45m",
                "fare_range": "₹900 - ₹1,800",
                "operators": ["Vande Bharat Express", "Shatabdi Express"],
                "terminals": ["New Delhi (NDLS)", "Jaipur (JP)"],
                "details": "Multiple daily express trains departing central New Delhi.",
            },
            "road_option": {
                "mode": "Road / Drive",
                "duration": "4h 30m",
                "fare_range": "₹3,500 - ₹5,000 for cab",
                "operators": ["NH 48", "Delhi-Jaipur Expressway"],
                "terminals": ["Delhi", "Jaipur"],
                "details": "270 km highway drive via the express corridor.",
            },
            "season_tips": "Book morning train seats 1-2 weeks in advance.",
            "summary": "Train is the most efficient choice between Delhi and Jaipur.",
        }

        plan_dict = build_trip_plan(
            destination="Jaipur",
            origin="Delhi",
            overview_summary="Regional trip from Delhi to Jaipur.",
            estimated_budget="₹15,000 - ₹25,000",
            recommendations=["Take the morning Vande Bharat train"],
            flight_data=flight_data,
        )

        flights = plan_dict["flights"]
        self.assertEqual(flights["primary_mode"], "Train")
        self.assertIn("Vande Bharat", flights["mode_recommendation"])
        self.assertIsNotNone(flights["train_option"])
        self.assertEqual(flights["train_option"]["duration"], "3h 45m")
        self.assertEqual(flights["train_option"]["fare_range"], "₹900 - ₹1,800")
        self.assertIsNotNone(flights["road_option"])
        self.assertEqual(flights["road_option"]["duration"], "4h 30m")

    def test_regional_transit_null_airlines_and_airports_coercion(self):
        """Verify that when an LLM returns null for airlines or airports on regional routes,
        Pydantic cleanly coerces them to empty lists and generates schema allowing null."""
        flight_data = {
            "origin": "Faridabad",
            "destination": "Mathura",
            "route_type": "Short Regional Route",
            "primary_mode": "Train",
            "mode_recommendation": "For the 140 km Faridabad-Mathura corridor, rail is the fastest option.",
            "duration": None,
            "fare_range": None,
            "airlines": None,  # Simulated LLM LLM tool output when flight is not viable
            "airports": None,  # Simulated LLM LLM tool output
            "train_option": {
                "mode": "Train",
                "duration": "2h 30m",
                "fare_range": "₹250 - ₹800",
                "operators": None,
                "terminals": None,
                "details": "Frequent daily trains.",
            },
            "road_option": None,
            "season_tips": "Book early.",
            "summary": "Faridabad to Mathura is best by train.",
        }

        # Direct model parsing
        model = TransitInfo(**flight_data)
        self.assertEqual(model.airlines, [])
        self.assertEqual(model.airports, [])
        self.assertIsNotNone(model.train_option)
        self.assertEqual(model.train_option.operators, [])
        self.assertEqual(model.train_option.terminals, [])

        # Schema verification: anyOf should allow null so LLM tool validator never rejects tool call
        schema = TransitInfo.model_json_schema()
        airlines_schema = schema["properties"]["airlines"]
        self.assertIn("anyOf", airlines_schema)
        allowed_types = [branch.get("type") for branch in airlines_schema["anyOf"]]
        self.assertIn("null", allowed_types)
        self.assertIn("array", allowed_types)

        # Plan assembly verification
        plan_dict = build_trip_plan(
            destination="Mathura",
            origin="Faridabad",
            overview_summary="Trip to Mathura.",
            flight_data=flight_data,
        )
        self.assertEqual(plan_dict["flights"]["airlines"], [])
        self.assertEqual(plan_dict["flights"]["airports"], [])
        self.assertEqual(plan_dict["flights"]["primary_mode"], "Train")

    def test_ground_route_suppresses_flight_legs_and_airports(self):
        """Verify that pure ground routes (Road / Drive, Train) have null flight duration,
        no airport legs, and assemble into a clean ground-only plan."""
        flight_data = {
            "origin": "Rishikesh",
            "destination": "Haridwar",
            "route_type": "Short Regional Route",
            "primary_mode": "Road / Drive",
            "mode_recommendation": "Direct road travel via NH 334 takes roughly 45 minutes for this 25 km trip.",
            "duration": None,
            "fare_range": None,
            "airlines": [],
            "airports": [],
            "departure_airport": None,
            "arrival_airport": None,
            "origin_to_airport_transit": None,
            "airport_to_destination_transit": None,
            "road_option": {
                "mode": "Road / Drive",
                "duration": "45 mins",
                "fare_range": "₹500 - ₹900",
                "operators": ["Auto / Cab", "Local Bus"],
                "terminals": ["Rishikesh", "Haridwar"],
                "details": "Direct highway drive along NH 334.",
            },
            "season_tips": "Avoid peak ghat pilgrimage hours.",
            "summary": "Road transit is the natural and fastest choice between Rishikesh and Haridwar.",
        }

        plan_dict = build_trip_plan(
            destination="Haridwar",
            origin="Rishikesh",
            overview_summary="Road trip from Rishikesh to Haridwar.",
            flight_data=flight_data,
        )

        flights = plan_dict["flights"]
        self.assertEqual(flights["primary_mode"], "Road / Drive")
        self.assertIsNone(flights["duration"])
        self.assertIsNone(flights["departure_airport"])
        self.assertIsNone(flights["arrival_airport"])
        self.assertIsNone(flights["origin_to_airport_transit"])
        self.assertIsNone(flights["airport_to_destination_transit"])
        self.assertIsNotNone(flights["road_option"])
        self.assertEqual(flights["road_option"]["duration"], "45 mins")

    def test_transit_info_defaults(self):
        """Verify TransitInfo starts with empty airline and airport lists."""
        info = TransitInfo(
            primary_mode="Train",
            mode_recommendation="High speed rail is optimal.",
            train_option=TransitOption(mode="Train", duration="2h", fare_range="₹800"),
        )
        self.assertEqual(info.primary_mode, "Train")
        self.assertEqual(info.airlines, [])
        self.assertEqual(info.airports, [])
        self.assertEqual(info.train_option.operators, [])

    def test_intent_question(self):
        """Verify that follow-up questions (e.g. food, spots, tips) produce valid question intent with needs_itinerary=False."""
        data = {
            "intent_type": "question",
            "destination": "Mumbai",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
            "refinement_summary": "Looking for the best Vadapav spots in Mumbai",
        }
        intent = Intent(**data)
        self.assertEqual(intent.intent_type, "question")
        self.assertEqual(intent.destination, "Mumbai")
        self.assertFalse(intent.needs_itinerary)
        self.assertFalse(intent.needs_flights)
        self.assertFalse(intent.needs_hotels)

    def test_dynamic_routing_logic(self):
        """Verify that choose_path dynamically selects execution paths based on classified intent."""
        from src.graph.workflow import choose_path

        # Advice: Q&A and recommendations -> fast advice step
        qa_state = {
            "intent": {"intent_type": "question"},
            "destination": "Mumbai",
            "query": "What are the best Vadapav places?",
        }
        self.assertEqual(choose_path(qa_state), "advice")

        # Planning: new trip -> start the fan-out node for both lanes
        initial_state = {
            "intent": {"intent_type": "new_trip"},
            "destination": "Tokyo",
            "query": "Plan a 7-day trip to Tokyo",
        }
        self.assertEqual(choose_path(initial_state), "plan")

        # Planning: itinerary edit -> start the fan-out node for both lanes
        modify_state = {
            "intent": {"intent_type": "edit_itinerary"},
            "destination": "Mumbai",
            "query": "Add a day trip to Alibaug on Day 3",
        }
        self.assertEqual(choose_path(modify_state), "plan")

    def test_graph_structure_and_compilation(self):
        """Verify that the StateGraph compiles cleanly with dynamic conditional routing and checkpointer."""
        from src.graph.workflow import build_graph, get_travel_graph

        uncompiled = build_graph()
        self.assertIn("router", uncompiled.nodes)
        self.assertIn("quick_reply", uncompiled.nodes)
        self.assertIn("advice", uncompiled.nodes)
        self.assertIn("start_planning", uncompiled.nodes)
        self.assertIn("trip_branch", uncompiled.nodes)
        self.assertIn("essentials", uncompiled.nodes)
        self.assertIn("finalize", uncompiled.nodes)
        self.assertNotIn("plan_start", uncompiled.nodes)
        self.assertNotIn("trip_plan", uncompiled.nodes)
        self.assertNotIn("synthesize", uncompiled.nodes)
        self.assertNotIn("final_agent", uncompiled.nodes)

        from src.graph.workflow import build_trip_branch

        branch = build_trip_branch()
        for node in ("flights", "hotels", "weather", "itinerary"):
            self.assertIn(node, branch.nodes)

        compiled = get_travel_graph()
        self.assertIsNotNone(compiled)

    def test_quick_reply_off_topic_intent_and_routing(self):
        """Verify off_topic queries short-circuit to quick_reply without planning fanout."""
        from src.graph.workflow import choose_path

        data = {
            "intent_type": "off_topic",
            "destination": "",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
        }
        intent = Intent(**data)
        self.assertEqual(intent.intent_type, "off_topic")
        self.assertFalse(intent.needs_flights)
        self.assertFalse(intent.needs_itinerary)

        state = {
            "intent": intent.model_dump(),
            "query": "Write a python script to invert a binary tree",
        }
        self.assertEqual(choose_path(state), "quick_reply")

    def test_quick_reply_needs_details_intent_and_routing(self):
        """Verify vague travel queries without a destination route to quick_reply."""
        from src.graph.workflow import choose_path

        data = {
            "intent_type": "needs_details",
            "destination": "",
            "needs_flights": False,
            "needs_hotels": False,
            "needs_weather": False,
            "needs_itinerary": False,
            "refinement_summary": "User wants a weekend trip but did not specify destination",
        }
        intent = Intent(**data)
        self.assertEqual(intent.intent_type, "needs_details")

        state = {
            "intent": intent.model_dump(),
            "query": "I want to go on a trip with my friends next weekend",
        }
        self.assertEqual(choose_path(state), "quick_reply")

    def test_quick_reply_execution(self):
        """Verify quick_reply returns conversational response without invoking LLM."""
        import asyncio
        from src.agents.quick_reply import quick_reply

        state = {
            "intent": {
                "intent_type": "off_topic",
                "reply_message": "Roamly is dedicated exclusively to travel planning.",
            },
            "query": "Can you do my calculus homework?",
        }
        result = asyncio.run(quick_reply(state))
        self.assertEqual(result["response_type"], "conversation")
        self.assertIn("Roamly is dedicated exclusively", result["messages"][0].content)

    def test_quick_reply_dynamic_fallback(self):
        """Verify quick_reply dynamically invokes LLM with zero hardcoded branches."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.quick_reply import quick_reply

        mock_llm = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "I specialize in travel planning. Try exploring 5 days in Tokyo!"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)

        state = {
            "intent": {
                "intent_type": "off_topic",
                "reply_message": None,
            },
            "query": "Write a python function to compute fibonacci numbers",
            "llm_calls": 0,
        }

        with patch("src.agents.quick_reply.get_llm", return_value=mock_llm):
            result = asyncio.run(quick_reply(state))

        self.assertEqual(result["response_type"], "conversation")
        self.assertIn("Tokyo", result["messages"][0].content)
        self.assertEqual(result["llm_calls"], 1)

    def test_international_trip_plan_assembly(self):
        """Verify that build_trip_plan cleanly handles international trips with non-INR currencies."""
        flight_data = {
            "origin": "London",
            "destination": "Paris",
            "route_type": "Short Regional Route",
            "primary_mode": "Train",
            "mode_recommendation": "Eurostar high-speed rail from St Pancras to Gare du Nord is faster and more convenient than flying.",
            "duration": None,
            "fare_range": None,
            "airlines": [],
            "airports": [],
            "train_option": {
                "mode": "Train",
                "duration": "2h 16m",
                "fare_range": "€78 - €140",
                "operators": ["Eurostar"],
                "terminals": ["London St Pancras", "Paris Gare du Nord"],
                "details": "Direct high-speed rail under the English Channel.",
            },
            "road_option": None,
            "season_tips": "Book Eurostar at least 4 weeks ahead for best fares.",
            "summary": "Eurostar is the optimal direct transit between London and Paris.",
        }
        hotel_data = [
            {
                "name": "Hotel Monge",
                "tier": "Boutique",
                "price_range": "€220 - €310/night",
                "location": "Latin Quarter, 5th Arrondissement",
                "amenities": ["Spa", "Tea Salon", "Courtyard"],
                "description": "Charming boutique hotel in the historic Latin Quarter.",
            }
        ]
        itinerary_data = [
            {
                "day_number": 1,
                "title": "Arrival and Latin Quarter Discovery",
                "morning": "Eurostar arrival at Gare du Nord and check-in",
                "afternoon": "Stroll Jardin des Plantes and Pantheon",
                "evening": "Bistro dinner along Rue Mouffetard",
                "highlights": ["Latin Quarter", "Jardin des Plantes"],
            }
        ]
        weather_data = {
            "current_conditions": "Partly cloudy",
            "temperature": "16°C - 21°C",
            "forecast_summary": "Mild spring weather with occasional light showers.",
            "packing_list": ["Light trench coat", "Comfortable walking shoes", "Compact umbrella"],
        }

        plan_dict = build_trip_plan(
            destination="Paris, France",
            origin="London, UK",
            overview_summary="High-speed rail journey from London to Paris.",
            estimated_budget="€850 - €1,250",
            recommendations=["Reserve Eurostar early", "Get Paris Museum Pass"],
            flight_data=flight_data,
            hotel_data=hotel_data,
            itinerary_data=itinerary_data,
            weather_data=weather_data,
            duration_days=3,
        )

        self.assertEqual(plan_dict["destination_title"], "Paris, France")
        self.assertEqual(plan_dict["estimated_budget"], "€850 - €1,250")
        self.assertEqual(plan_dict["hotels"][0]["price_range"], "€220 - €310/night")
        self.assertEqual(plan_dict["flights"]["train_option"]["fare_range"], "€78 - €140")
        self.assertEqual(plan_dict["flights"]["primary_mode"], "Train")

    def test_proactive_refinement_levers_in_trip_plan(self):
        """Verify build_trip_plan preserves follow-up suggestions for traveler customization."""
        prompts = [
            "Extend to 4 days to include a day trip to Versailles",
            "Switch to boutique stays in Saint-Germain under €180",
            "Make Day 2 more relaxed with evening Seine cruise",
        ]
        plan_dict = build_trip_plan(
            destination="Paris",
            overview_summary="Customizable 3-day Paris trip.",
            followup_suggestions=prompts,
        )
        self.assertEqual(len(plan_dict["followup_suggestions"]), 3)
        self.assertIn("Versailles", plan_dict["followup_suggestions"][0])

    def test_router_clarification_for_missing_origin_preserves_destination(self):
        """Verify that when a destination is identified without origin, router retains destination for multi-turn state."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.router import classify_intent

        mock_structured_llm = MagicMock()
        mock_intent = Intent(
            intent_type="needs_details",
            destination="Boston",
            origin=None,
            needs_flights=False,
            needs_hotels=False,
            needs_weather=False,
            needs_itinerary=False,
        )
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_intent)

        state = {
            "query": "Plan a trip to Boston",
            "destination": "",
            "origin": "",
            "flights": "",
            "hotels": "",
            "itinerary_text": "",
            "llm_calls": 0,
        }

        with patch("src.agents.router.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(classify_intent(state))

        self.assertEqual(result["destination"], "Boston")
        self.assertEqual(result["origin"], "")
        self.assertEqual(result["intent"]["intent_type"], "needs_details")
        # The router preserves destination; legacy reply_message is not in the schema.
        self.assertNotIn("reply_message", result["intent"])

    def test_router_multi_turn_origin_resolution(self):
        """Verify that on Turn 2, router uses existing destination and extracts origin to initiate full planning."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.router import classify_intent

        mock_structured_llm = MagicMock()
        mock_intent = Intent(
            intent_type="new_trip",
            destination="Boston",
            origin="Delhi",
            duration_days=5,
            needs_flights=True,
            needs_hotels=True,
            needs_weather=True,
            needs_itinerary=True,
            refinement_summary="Departing from Delhi to Boston for 5 days",
        )
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_intent)

        state = {
            "query": "I am departing from Delhi for 5 days",
            "destination": "Boston",
            "origin": "",
            "flights": "",
            "hotels": "",
            "itinerary_text": "",
            "llm_calls": 1,
        }

        with patch("src.agents.router.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(classify_intent(state))

        self.assertEqual(result["destination"], "Boston")
        self.assertEqual(result["origin"], "Delhi")
        self.assertEqual(result["intent"]["intent_type"], "new_trip")
        self.assertTrue(result["intent"]["needs_flights"])
        self.assertTrue(result["intent"]["needs_itinerary"])

    def test_itinerary_prompt_incorporates_origin_and_jet_lag_pacing(self):
        """Verify ITINERARY_PROMPT formats with origin and transit arrival pacing rules."""
        from src.agents.prompts import IMAGE_INTENT_RULES, ITINERARY_PROMPT

        prompt = ITINERARY_PROMPT.format(
            destination="Boston",
            query="Add a day trip to Salem",
            origin="Delhi",
            requested_duration="5 Days",
            flights="22h flight with 1 layover.",
            hotels="Downtown stays.",
            weather="Mild autumn weather.",
            itinerary_constraints=(
                "- Duration: 5 days / 4 nights. Emit Day 1 through Day 5.\n"
                "- Departure origin: Delhi\n"
                "- Currency Rule: Quote every price in USD ($).\n"
                "- Trip type: Round trip / return journey."
            ),
            existing_context="No prior itinerary (new trip).",
            refinement_context="Initial planning.",
            image_rules=IMAGE_INTENT_RULES,
        )
        self.assertIn("Current Request: Add a day trip to Salem", prompt)
        self.assertIn("Departure Origin: Delhi", prompt)
        self.assertIn("Boston", prompt)
        self.assertIn("Arrival and departure pacing", prompt)
        self.assertIn("jet-lag recovery", prompt)
        self.assertIn("Duration: 5 days / 4 nights", prompt)
        self.assertIn("image_query", prompt)

    def test_weather_mcp_server_daily_aggregation_for_timeline(self):
        """Verify Weather MCP server aggregates 3-hour raw forecasts into daily timeline forecasts."""
        from unittest.mock import MagicMock, patch
        from src.mcp_servers.weather_server import get_forecast

        mock_api_response = {
            "list": [
                {
                    "dt_txt": "2026-11-12 09:00:00",
                    "main": {"temp": 16.0, "humidity": 60},
                    "weather": [{"description": "clear sky"}],
                    "pop": 0.0,
                },
                {
                    "dt_txt": "2026-11-12 15:00:00",
                    "main": {"temp": 22.0, "humidity": 45},
                    "weather": [{"description": "clear sky"}],
                    "pop": 0.0,
                },
                {
                    "dt_txt": "2026-11-13 12:00:00",
                    "main": {"temp": 18.0, "humidity": 70},
                    "weather": [{"description": "light rain"}],
                    "pop": 0.6,
                },
            ]
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = mock_api_response

        with patch("requests.get", return_value=mock_resp):
            result = get_forecast("Tokyo")

        self.assertEqual(result["city"], "Tokyo")
        self.assertEqual(len(result["daily_forecast"]), 2)
        day1 = result["daily_forecast"][0]
        self.assertEqual(day1["date"], "2026-11-12")
        self.assertEqual(day1["temp_min"], 16.0)
        self.assertEqual(day1["temp_max"], 22.0)
        self.assertEqual(day1["weather"], "Clear sky")
        self.assertEqual(result["forecast_start"], "2026-11-12")
        self.assertEqual(result["forecast_end"], "2026-11-13")

    def test_weather_uses_openweather_mcp_with_dynamic_synthesis(self):
        """Verify check_weather uses OpenWeather MCP multi-day timeline metrics and dynamically synthesizes Weather."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.weather import check_weather

        state = {
            "destination": "Tokyo",
            "travel_dates": "Nov 12 to 15",
            "travel_start_date": "2026-11-12",
            "travel_end_date": "2026-11-15",
            "intent": {
                "primary_city": "Tokyo",
                "needs_weather": True,
                "travel_dates": "Nov 12 to 15",
                "timeline_precision": "exact",
                "travel_start_date": "2026-11-12",
                "travel_end_date": "2026-11-15",
            },
            "llm_calls": 0,
        }

        mock_forecast = {
            "city": "Tokyo",
            "forecast_start": "2026-11-12",
            "forecast_end": "2026-11-16",
            "daily_forecast": [
                {"date": "2026-11-12", "day": "Thursday", "temp_max": 21.0, "temp_min": 14.0, "weather": "Sunny", "humidity": 48, "rain_probability": 0},
                {"date": "2026-11-13", "day": "Friday", "temp_max": 19.0, "temp_min": 13.0, "weather": "Partly cloudy", "humidity": 55, "rain_probability": 10},
                {"date": "2026-11-14", "day": "Saturday", "temp_max": 18.0, "temp_min": 12.0, "weather": "Cloudy", "humidity": 60, "rain_probability": 20},
                {"date": "2026-11-15", "day": "Sunday", "temp_max": 17.0, "temp_min": 11.0, "weather": "Light rain", "humidity": 65, "rain_probability": 40},
            ],
        }

        mock_structured_llm = MagicMock()
        mock_weather_plan = Weather(
            timeline="Nov 12 to 15",
            current_conditions="Sunny to partly cloudy, 50% humidity",
            temperature="13°C - 21°C",
            forecast_summary="Pleasant autumn weather across the travel timeline.",
            packing_list=["Light jacket", "Comfortable walking shoes", "Sunglasses"],
            source="openweather",
        )
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_weather_plan)

        with patch("src.agents.weather.forecast_mcp_search", new=AsyncMock(return_value=mock_forecast)) as mock_search, \
             patch("src.agents.weather.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(check_weather(state))

        mock_search.assert_called_once_with("Tokyo")
        self.assertEqual(result["weather_data"]["source"], "openweather")
        self.assertEqual(result["weather_data"]["timeline"], "Nov 12 to 15")
        self.assertEqual(result["weather_data"]["temperature"], "13°C - 21°C")
        self.assertIn("Light jacket", result["weather_data"]["packing_list"])
        self.assertEqual(result["llm_calls"], 1)

    def test_itinerary_completes_plan_and_messages_directly(self):
        """Verify plan_itinerary synthesizes the trip plan, formats messages, and assembles the plan directly to END with zero redundant downstream nodes."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.itinerary import plan_itinerary
        from src.models.trip import ItineraryDay, Itinerary

        # Case 1: Modifying an established plan (needs_itinerary=False with existing itinerary model)
        state_existing = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {"duration_days": 4, "needs_itinerary": False},
            "summary": "4-day cultural exploration in Kyoto with bullet train transit.",
            "estimated_budget": "¥60,000 - ¥90,000",
            "recommendations": ["Book Shinkansen tickets early", "Reserve temple visits in the morning"],
            "followup_suggestions": ["Extend to 5 days to include Nara", "Add a traditional tea ceremony"],
            "itinerary_days": [
                {
                    "day_number": 1,
                    "title": "Arrival in Kyoto",
                    "morning": "Shinkansen from Tokyo",
                    "afternoon": "Gion walk",
                    "evening": "Dinner in Pontocho",
                    "highlights": ["Gion"],
                }
            ],
            "llm_calls": 0,
        }

        with patch("src.agents.itinerary.get_structured_llm") as mock_get_llm:
            result_existing = asyncio.run(plan_itinerary(state_existing))

        mock_get_llm.assert_not_called()
        self.assertEqual(result_existing["plan"]["destination_title"], "Kyoto")
        self.assertEqual(result_existing["plan"]["estimated_budget"], "¥60,000 - ¥90,000")
        self.assertEqual(result_existing["plan"]["overview_summary"], state_existing["summary"])
        self.assertEqual(len(result_existing["plan"]["followup_suggestions"]), 2)
        self.assertEqual(result_existing["image_query"], None)
        self.assertEqual(result_existing["image_kind"], "none")
        self.assertEqual(result_existing["llm_calls"], 0)
        self.assertIn("## Trip Summary", result_existing["messages"][0].content)

        # Case 2: Fresh itinerary generation (needs_itinerary=True) synthesizes plan and messages
        state_fresh = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "intent": {
                "duration_days": 2,
                "needs_itinerary": True,
                "refinement_summary": "Add a day trip to Nara on Day 2",
            },
            "flights": "Bullet train from Tokyo (2h 15m).",
            "hotels": "Traditional Ryokan in Gion.",
            "weather": "Pleasant autumn 18°C.",
            "llm_calls": 0,
        }

        mock_plan = Itinerary(
            image_query="Nara",
            image_kind="destination",
            duration_days=2,
            summary="A memorable 2-day trip to Kyoto featuring bullet train transit and iconic temples.",
            estimated_budget="¥35,000 - ¥50,000",
            recommendations=["Take the Tokaido Shinkansen", "Visit Fushimi Inari early"],
            followup_suggestions=["Add a day in Arashiyama", "Upgrade to a traditional machiya"],
            days=[
                ItineraryDay(
                    day_number=1,
                    title="Arrival and Eastern Temples",
                    morning="Morning bullet train to Kyoto and check-in",
                    afternoon="Explore Kiyomizu-dera and Higashiyama",
                    evening="Dinner in Pontocho Alley",
                    highlights=["Kiyomizu-dera"],
                ),
                ItineraryDay(
                    day_number=2,
                    title="Arashiyama Bamboo Grove",
                    morning="Walk through the Bamboo Grove and Tenryu-ji",
                    afternoon="Kinkaku-ji Golden Pavilion",
                    evening="Return transit",
                    highlights=["Arashiyama", "Kinkaku-ji"],
                ),
            ],
        )

        mock_chain = MagicMock()
        mock_chain.ainvoke = AsyncMock(return_value=mock_plan)

        with patch("src.agents.itinerary.get_structured_llm", return_value=mock_chain):
            result_fresh = asyncio.run(plan_itinerary(state_fresh))

        self.assertEqual(len(result_fresh["itinerary_days"]), 2)
        self.assertEqual(result_fresh["plan"]["destination_title"], "Kyoto")
        self.assertEqual(result_fresh["plan"]["estimated_budget"], "¥35,000 - ¥50,000")
        self.assertEqual(result_fresh["image_query"], "Nara")
        self.assertEqual(result_fresh["image_kind"], "destination")
        self.assertEqual(result_fresh["llm_calls"], 1)
        self.assertIn("## Trip Summary", result_fresh["messages"][0].content)
        self.assertIn("¥35,000 - ¥50,000", result_fresh["messages"][0].content)

    def test_flights_local_same_city_traveler_dynamic_transit(self):
        """Verify find_flights evaluates local city transit dynamically with zero hardcoded boilerplate."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.flights import find_flights

        state = {
            "destination": "Tokyo",
            "origin": "Tokyo",
            "intent": {"needs_flights": True},
            "llm_calls": 0,
        }

        mock_structured_llm = MagicMock()
        mock_transit_info = TransitInfo(
            origin="Tokyo",
            destination="Tokyo",
            route_type="Local Stay / Same City",
            primary_mode="Local Transit",
            mode_recommendation="Navigate Tokyo via the Yamanote Line, Tokyo Metro 72-hour pass, and walking.",
            summary="Explore Tokyo using the city subway and rail network.",
        )
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_transit_info)

        with patch("src.agents.flights.tavily_mcp_search", new=AsyncMock(return_value="Tokyo Metro passes and Yamanote line")), \
             patch("src.agents.flights.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(find_flights(state))

        self.assertEqual(result["flight_data"]["primary_mode"], "Local Transit")
        self.assertEqual(result["flight_data"]["route_type"], "Local Stay / Same City")
        self.assertIn("Yamanote", result["flight_data"]["mode_recommendation"])
        self.assertEqual(result["llm_calls"], 1)

    def test_weather_single_call_execution(self):
        """Verify check_weather executes in a single structured LLM call without intermediate timeline decision calls."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.weather import check_weather

        state = {
            "destination": "Paris",
            "travel_dates": "July 2027",
            "intent": {
                "primary_city": "Paris",
                "needs_weather": True,
                "travel_dates": "July 2027",
                "timeline_precision": "month",
            },
            "llm_calls": 0,
        }

        mock_forecast = {
            "city": "Paris",
            "daily_forecast": [
                {"date": "2026-11-12", "day": "Thursday", "temp_max": 12.0, "temp_min": 6.0, "weather": "Cloudy", "humidity": 75, "rain_probability": 20},
            ],
        }

        mock_weather_plan = Weather(
            timeline="July 2027",
            current_conditions="Warm summer conditions with sunny intervals, 20°C - 28°C",
            temperature="18°C - 28°C",
            forecast_summary="Summer climate in Paris is warm with long daylight hours.",
            packing_list=["Breathable summer clothes", "Sunscreen", "Light evening cardigan"],
            source="live_search",
        )

        mock_structured_llm = MagicMock()
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_weather_plan)
        mock_climate_search = AsyncMock(
            return_value="Paris in July: warm summers, average highs 25°C, lows 15°C, low rainfall."
        )

        with patch("src.agents.weather.forecast_mcp_search", new=AsyncMock(return_value=mock_forecast)), \
             patch("src.agents.weather.tavily_mcp_search", new=mock_climate_search), \
             patch("src.agents.weather.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(check_weather(state))

        # The November forecast does not cover July 2027, so it must not be
        # presented as the trip forecast; seasonal climate research is used.
        self.assertEqual(result["weather_data"]["source"], "live_search")
        self.assertEqual(result["weather_data"]["timeline"], "July 2027")
        self.assertIn("Breathable summer clothes", result["weather_data"]["packing_list"])
        self.assertEqual(result["llm_calls"], 1)
        mock_climate_search.assert_awaited_once()
        self.assertIn("Paris", mock_climate_search.await_args.args[0])
        self.assertIn("July 2027", mock_climate_search.await_args.args[0])
        human_prompt = mock_structured_llm.ainvoke.await_args.args[0][1].content
        self.assertIn("SEASONAL CLIMATE GUIDANCE", human_prompt)
        self.assertNotIn("Daytime: 12.0°C", human_prompt)

    def test_advice_unbounded_context_and_direct_search(self):
        """Verify answer_question extracts full multi-day itinerary context, emits structured follow-up suggestions, and executes with single LLM call."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.advice import answer_question
        from src.models.trip import Advice

        state = {
            "query": "What are the best street food spots?",
            "destination": "Mumbai",
            "origin": "Delhi",
            "itinerary_days": [
                {"day_number": i, "title": f"Explore District {i}", "morning": f"Visit Site {i}", "afternoon": f"Tour {i}", "evening": f"Dine {i}"}
                for i in range(1, 9)
            ],
            "llm_calls": 0,
        }

        mock_structured_llm = MagicMock()
        mock_response = Advice(
            answer="Visit Sardar Refreshments near Tardeo for iconic Pav Bhaji.",
            followup_suggestions=[
                "Where can I find authentic street food near Marine Drive?",
                "Add an evening food walk to Day 2",
            ],
            image_query="Pav bhaji",
            image_kind="food",
        )
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_response)

        with patch("src.agents.advice.tavily_mcp_search", new=AsyncMock(return_value="Sardar Refreshments Pav Bhaji")), \
             patch("src.agents.advice.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(answer_question(state))

        self.assertEqual(result["response_type"], "conversation")
        self.assertIn("Sardar Refreshments", result["messages"][0].content)
        self.assertEqual(len(result["followup_suggestions"]), 2)
        self.assertIn("Marine Drive", result["followup_suggestions"][0])
        self.assertEqual(result["image_query"], "Pav bhaji")
        self.assertEqual(result["image_kind"], "food")
        self.assertEqual(result["llm_calls"], 1)

    def test_advice_image_fields_are_coerced(self):
        """Image intent is safe for the UI even when the model is loose."""
        from src.models.trip import Advice

        supported = Advice(
            answer="Ramen is a must.",
            image_query="  Spicy   ramen  ",
            image_kind="food",
        )
        self.assertEqual(supported.image_query, "Spicy ramen")
        self.assertEqual(supported.image_kind, "food")

        invalid_kind = Advice(
            answer="Ramen is a must.",
            image_query="Ramen",
            image_kind="Dish",
        )
        self.assertEqual(invalid_kind.image_kind, "none")
        self.assertIsNone(invalid_kind.image_query)

        question = Advice(
            answer="Try the market.",
            image_query="Where should I eat?",
            image_kind="food",
        )
        self.assertIsNone(question.image_query)

        no_kind = Advice(answer="General advice.", image_query="Ramen")
        self.assertEqual(no_kind.image_kind, "none")
        self.assertIsNone(no_kind.image_query)

        unknown_kind = Advice(answer="General advice.", image_kind="nightlife")
        self.assertEqual(unknown_kind.image_kind, "none")

        place_name = Advice(
            answer="Isfahan is known for its bridges.",
            image_query="Isfahan",
            image_kind="destination",
        )
        self.assertEqual(place_name.image_query, "Isfahan")

    def test_itinerary_uses_shared_image_intent_validation(self):
        """Plan edits can name a new place without duplicating Advice validators."""
        from src.models.trip import Itinerary

        edit = Itinerary(image_query="Nara", image_kind="destination")
        self.assertEqual(edit.image_query, "Nara")
        self.assertEqual(edit.image_kind, "destination")

        no_kind = Itinerary(image_query="Nara", image_kind="none")
        self.assertEqual(no_kind.image_kind, "none")
        self.assertIsNone(no_kind.image_query)

        question = Itinerary(
            image_query="Where should I go?",
            image_kind="destination",
        )
        self.assertIsNone(question.image_query)

    def test_intent_search_queries(self):
        """Verify Intent accepts and stores pre-generated search queries for research steps."""
        intent = Intent(
            intent_type="new_trip",
            destination="Rome",
            origin="London",
            needs_flights=True,
            needs_hotels=True,
            flight_search_query="London to Rome flights train transit fares",
            hotel_search_query="Rome boutique hotels Trastevere rates",
        )
        self.assertEqual(intent.flight_search_query, "London to Rome flights train transit fares")
        self.assertEqual(intent.hotel_search_query, "Rome boutique hotels Trastevere rates")

    def test_hotels_streamlined_execution(self):
        """Verify find_hotels uses pre-formulated search query from intent with single LLM call."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from src.agents.hotels import find_hotels
        from src.models.trip import HotelList, Hotel

        state = {
            "destination": "Rome",
            "query": "Boutique hotels near Trastevere",
            "intent": {
                "needs_hotels": True,
                "refinement_summary": "Boutique stays",
                "hotel_search_query": "Rome boutique hotels Trastevere prices",
            },
            "llm_calls": 0,
        }

        mock_hotels = HotelList(
            hotels=[
                Hotel(
                    name="Donna Camilla Savelli",
                    tier="Boutique",
                    price_range="€180/night",
                    location="Trastevere",
                    amenities=["Rooftop terrace", "Courtyard garden"],
                    description="Historic boutique hotel in a former monastery.",
                ),
                Hotel(
                    name="Trastevere Terrace",
                    tier="Boutique",
                    price_range="€170/night",
                    location="Trastevere",
                    description="Boutique stay in Trastevere.",
                ),
                Hotel(
                    name="Riverside Inn",
                    tier="Recommended",
                    price_range="€150/night",
                    location="Trastevere",
                    description="Comfortable riverside option.",
                ),
            ]
        )
        mock_structured_llm = MagicMock()
        mock_structured_llm.ainvoke = AsyncMock(return_value=mock_hotels)

        with patch("src.agents.hotels.tavily_mcp_search", new=AsyncMock(return_value="Donna Camilla Savelli")) as mock_tavily, \
             patch("src.agents.hotels.get_structured_llm", return_value=mock_structured_llm):
            result = asyncio.run(find_hotels(state))

        mock_tavily.assert_called_once_with("Rome boutique hotels Trastevere prices")
        self.assertEqual(len(result["hotel_data"]), 3)
        self.assertEqual(result["hotel_data"][0]["tier"], "Boutique")
        self.assertEqual(result["hotel_data"][0]["name"], "Donna Camilla Savelli")
        self.assertEqual(result["llm_calls"], 1)

    def test_turn_one_component_skip_flag_respected(self):
        """Verify every research step returns an empty dict when its intent flag is off."""
        import asyncio
        from src.agents.flights import find_flights
        from src.agents.hotels import find_hotels
        from src.agents.weather import check_weather
        from src.agents.itinerary import plan_itinerary

        state = {
            "destination": "Mumbai",
            "intent": {
                "needs_flights": False,
                "needs_hotels": False,
                "needs_weather": False,
                "needs_itinerary": False,
            },
        }

        self.assertEqual(asyncio.run(find_flights(state)), {})
        self.assertEqual(asyncio.run(find_hotels(state)), {})
        self.assertEqual(asyncio.run(check_weather(state)), {})
        self.assertEqual(asyncio.run(plan_itinerary(state)), {})

    def test_build_response_llm_call_tracking(self):
        """Verify _build_response accurately captures run-level LLM calls and defaults."""
        from langchain_core.messages import AIMessage
        from src.graph.runner import _build_response

        mock_result = {
            "messages": [AIMessage(content="Trip itinerary generated.")],
            "response_type": "plan",
            "plan": {"destination_title": "Tokyo"},
            "llm_calls": 7,
        }

        # With run_llm_calls provided (subtracted initial checkpoint calls)
        formatted = _build_response("thread_123", mock_result, run_llm_calls=2)
        self.assertEqual(formatted["llm_calls"], 2)
        self.assertEqual(formatted["response_type"], "plan")
        self.assertEqual(formatted["answer"], "Trip itinerary generated.")
        self.assertEqual(formatted["followup_suggestions"], [])

        # With follow-up suggestions from plan
        mock_result_with_prompts = {
            "messages": [AIMessage(content="Plan")],
            "response_type": "plan",
            "plan": {"destination_title": "Tokyo", "followup_suggestions": ["Add a day trip to Kamakura"]},
        }
        formatted_prompts = _build_response("thread_123", mock_result_with_prompts)
        self.assertEqual(formatted_prompts["followup_suggestions"], ["Add a day trip to Kamakura"])

        # Without run_llm_calls fallback
        formatted_default = _build_response("thread_123", mock_result)
        self.assertEqual(formatted_default["llm_calls"], 7)

    def test_stream_travel_agent_emits_realtime_events(self):
        """Verify stream_travel_agent yields start, node_complete, and complete events."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from langchain_core.messages import AIMessage
        from src.graph.runner import stream_travel_agent

        mock_graph = MagicMock()

        # Mock graph.astream yielding chunks for node execution
        async def fake_astream(*args, **kwargs):
            yield {
                "router": {
                    "destination": "Kyoto",
                    "origin": "Tokyo",
                    "intent": {"intent_type": "new_trip"},
                }
            }
            yield {"flights": {}}
            yield {"hotels": {}}
            yield {"weather": {}}
            yield {"essentials": {}}
            yield {"itinerary": {}}

        mock_graph.astream = fake_astream

        mock_final_snapshot = MagicMock()
        mock_final_snapshot.values = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "messages": [AIMessage(content="Kyoto 3-day plan ready.")],
            "llm_calls": 5,
            "flights": "Train details",
            "hotels": "Ryokan details",
            "weather": "Sunny 20C",
            "itinerary_text": "Day 1-3 details",
            "plan": {
                "destination_title": "Kyoto",
                "overview_summary": "Plan",
                "itinerary_days": [],
            },
            "response_type": "plan",
        }
        mock_graph.aget_state = AsyncMock(return_value=mock_final_snapshot)

        async def collect_events():
            events = []
            async for ev in stream_travel_agent(
                "Plan a trip to Kyoto",
                thread_id="test_stream_123",
                user_id="test-user",
            ):
                events.append(ev)
            return events

        with patch("src.graph.runner._require_api_key"), \
             patch("src.graph.runner.get_travel_graph", return_value=mock_graph):
            events = asyncio.run(collect_events())

        # Verify event sequence
        event_types = [e["event"] for e in events]
        self.assertEqual(event_types[0], "start")
        self.assertEqual(events[0]["thread_id"], "test_stream_123")

        node_events = [e for e in events if e["event"] == "node_complete"]
        nodes_emitted = [e["node"] for e in node_events]
        self.assertIn("router", nodes_emitted)
        self.assertIn("flights", nodes_emitted)
        self.assertIn("hotels", nodes_emitted)
        self.assertIn("weather", nodes_emitted)
        self.assertIn("essentials", nodes_emitted)
        self.assertIn("itinerary", nodes_emitted)

        router_event = next(e for e in node_events if e["node"] == "router")
        self.assertEqual(router_event["destination"], "Kyoto")
        self.assertEqual(router_event["origin"], "Tokyo")
        self.assertIs(router_event["needs_essentials"], True)

        self.assertEqual(event_types[-1], "complete")
        complete_event = events[-1]
        self.assertTrue(complete_event["result"]["success"])
        self.assertEqual(complete_event["result"]["destination"], "Kyoto")
        self.assertEqual(complete_event["result"]["llm_calls"], 5)

    def test_stream_router_event_exposes_activation_flags(self):
        """The router event tells clients which research steps will actually run."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from langchain_core.messages import AIMessage
        from src.graph.runner import stream_travel_agent

        mock_graph = MagicMock()

        async def fake_astream(*args, **kwargs):
            yield {
                "router": {
                    "destination": "Kyoto",
                    "origin": "Tokyo",
                    "intent": {
                        "intent_type": "change_hotels",
                        "needs_flights": False,
                        "needs_hotels": True,
                        "needs_weather": False,
                        "needs_itinerary": True,
                    },
                }
            }
            # LangGraph reports a skipped step as an empty (None) update.
            yield {"flights": None}
            yield {"hotels": {"hotels": "Ryokan details"}}
            yield {"weather": None}
            yield {"essentials": None}
            yield {"itinerary": {"itinerary_text": "Day 1-3 details"}}

        mock_graph.astream = fake_astream

        mock_snapshot = MagicMock()
        mock_snapshot.values = {
            "user_id": "test-user",
            "destination": "Kyoto",
            "origin": "Tokyo",
            "messages": [AIMessage(content="Kyoto plan updated.")],
            "query": "Plan a trip to Kyoto",
            "plan": {"essentials": {"country_code": "JP"}},
            "llm_calls": 3,
            "response_type": "plan",
        }
        mock_graph.aget_state = AsyncMock(return_value=mock_snapshot)

        async def collect_events():
            events = []
            async for ev in stream_travel_agent(
                "Switch to boutique stays under $150/night",
                thread_id="test_stream_flags",
                user_id="test-user",
            ):
                events.append(ev)
            return events

        with patch("src.graph.runner._require_api_key"), \
             patch("src.graph.runner.get_travel_graph", return_value=mock_graph):
            events = asyncio.run(collect_events())

        router_event = next(e for e in events if e.get("node") == "router")
        self.assertEqual(router_event["intent_type"], "change_hotels")
        self.assertIs(router_event["needs_flights"], False)
        self.assertIs(router_event["needs_hotels"], True)
        self.assertIs(router_event["needs_weather"], False)
        self.assertIs(router_event["needs_itinerary"], True)
        self.assertIs(router_event["needs_essentials"], False)

        # Skipped steps still announce completion despite their empty update.
        nodes_emitted = [e["node"] for e in events if e["event"] == "node_complete"]
        self.assertEqual(
            nodes_emitted,
            [
                "router",
                "flights",
                "hotels",
                "weather",
                "essentials",
                "itinerary",
            ],
        )
        self.assertEqual(events[-1]["event"], "complete")

    def test_stream_emits_node_start_events_from_langgraph_debug_stream(self):
        """The UI gets real node start events instead of guessing from timings."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from langchain_core.messages import AIMessage
        from src.graph.runner import stream_travel_agent

        mock_graph = MagicMock()

        async def fake_astream(*args, **kwargs):
            yield ("debug", {"type": "task", "payload": {"name": "router"}})
            yield (
                "updates",
                {
                    "router": {
                        "destination": "Kyoto",
                        "origin": "Tokyo",
                        "intent": {
                            "intent_type": "new_trip",
                            "needs_flights": True,
                            "needs_hotels": False,
                            "needs_weather": False,
                            "needs_itinerary": True,
                        },
                    }
                },
            )
            yield ("debug", {"type": "task", "payload": {"name": "flights"}})
            yield ("updates", {"flights": {"flights": "Train details"}})
            yield ("debug", {"type": "task", "payload": {"name": "itinerary"}})
            yield ("updates", {"itinerary": {"itinerary_text": "Plan."}})

        mock_graph.astream = fake_astream

        mock_snapshot = MagicMock()
        mock_snapshot.values = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "messages": [AIMessage(content="Kyoto plan ready.")],
            "llm_calls": 4,
            "plan": {
                "destination_title": "Kyoto",
                "overview_summary": "Plan",
                "itinerary_days": [],
            },
            "response_type": "plan",
        }
        mock_graph.aget_state = AsyncMock(return_value=mock_snapshot)

        async def collect_events():
            return [
                event
                async for event in stream_travel_agent(
                    "Plan a trip to Kyoto",
                    thread_id="test_stream_start_events",
                    user_id="test-user",
                )
            ]

        with patch("src.graph.runner._require_api_key"), \
             patch("src.graph.runner.get_travel_graph", return_value=mock_graph):
            events = asyncio.run(collect_events())

        starts = [e["node"] for e in events if e["event"] == "node_start"]
        completes = [e["node"] for e in events if e["event"] == "node_complete"]
        self.assertEqual(starts, ["router", "flights", "itinerary"])
        self.assertEqual(completes, ["router", "flights", "itinerary"])

        # Each started node finishes before the next one starts.
        ordered = [e.get("node") for e in events if e["event"] in ("node_start", "node_complete")]
        self.assertEqual(
            ordered,
            ["router", "router", "flights", "flights", "itinerary", "itinerary"],
        )

    def test_stream_router_event_skips_essentials_on_itinerary_edit_with_existing_block(self):
        """Itinerary edits reuse the established essentials instead of re-running them."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock, patch
        from langchain_core.messages import AIMessage
        from src.graph.runner import stream_travel_agent

        mock_graph = MagicMock()

        async def fake_astream(*args, **kwargs):
            yield {
                "router": {
                    "destination": "Kyoto",
                    "origin": "Tokyo",
                    "intent": {
                        "intent_type": "edit_itinerary",
                        "needs_flights": False,
                        "needs_hotels": False,
                        "needs_weather": False,
                        "needs_itinerary": True,
                    },
                }
            }
            yield {"flights": None}
            yield {"hotels": None}
            yield {"weather": None}
            yield {"essentials": None}
            yield {"itinerary": {"itinerary_text": "Updated plan."}}

        mock_graph.astream = fake_astream

        mock_snapshot = MagicMock()
        mock_snapshot.values = {
            "destination": "Kyoto",
            "origin": "Tokyo",
            "messages": [AIMessage(content="Kyoto plan updated.")],
            "llm_calls": 2,
            "plan": {
                "destination_title": "Kyoto",
                "overview_summary": "Plan",
                "itinerary_days": [],
            },
            "response_type": "plan",
        }
        mock_graph.aget_state = AsyncMock(return_value=mock_snapshot)

        async def collect_events():
            return [
                event
                async for event in stream_travel_agent(
                    "Add a day trip to Nara on Day 3",
                    thread_id="test_stream_edit",
                    user_id="test-user",
                )
            ]

        with patch("src.graph.runner._require_api_key"), \
             patch("src.graph.runner.get_travel_graph", return_value=mock_graph), \
             patch(
                 "src.graph.runner._load_existing_state",
                 new=AsyncMock(
                     return_value={
                         "user_id": "test-user",
                         "essentials": {"phrases": []},
                         "llm_calls": 0,
                     }
                 ),
             ):
            events = asyncio.run(collect_events())

        router_event = next(e for e in events if e.get("node") == "router")
        self.assertEqual(router_event["intent_type"], "edit_itinerary")
        self.assertIs(router_event["needs_itinerary"], True)
        self.assertIs(router_event["needs_essentials"], False)

    def test_build_input_accepts_legacy_state_keys(self):
        """Verify threads saved before the rename keep their trip context."""
        from src.graph.runner import _build_input, _merge_legacy_channels

        values = {"user_id": "guest-1", "estimated_budget": "40,000 JPY"}
        raw = {
            "user_query": "Plan a trip to Kyoto",
            "flight_results": "Train details",
            "hotel_results": "Ryokan details",
            "weather_results": "Sunny 20C",
            "itinerary_model": [{"day_number": 1, "title": "Arrival"}],
            "itinerary": "Day 1 details",
            "trip_summary": "A calm trip.",
            "followup_history": ["hi"],
            "essentials_data": {"phrases": []},
        }

        merged = _merge_legacy_channels(values, raw)
        self.assertEqual(merged["query"], "Plan a trip to Kyoto")
        self.assertEqual(merged["flights"], "Train details")
        self.assertEqual(merged["essentials"], {"phrases": []})

        prepared = _build_input("Add a day trip", merged, "guest-1")
        self.assertEqual(prepared["flights"], "Train details")
        self.assertEqual(prepared["itinerary_text"], "Day 1 details")
        self.assertEqual(prepared["itinerary_days"][0]["title"], "Arrival")
        self.assertEqual(prepared["summary"], "A calm trip.")
        self.assertEqual(prepared["estimated_budget"], "40,000 JPY")
        self.assertEqual(prepared["history"], ["hi", "Add a day trip"])

    def test_load_existing_state_reads_legacy_checkpoint_channels(self):
        """Verify old checkpoints are read from the stored blob once on resume."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        from src.graph.runner import _load_existing_state

        config = {"configurable": {"thread_id": "thread-legacy"}}
        saved = MagicMock()
        saved.checkpoint = {
            "channel_values": {
                "user_query": "Plan a trip to Kyoto",
                "flight_results": "Train details",
            }
        }
        checkpointer = MagicMock()
        checkpointer.aget_tuple = AsyncMock(return_value=saved)

        graph = MagicMock()
        graph.checkpointer = checkpointer
        graph.aget_state = AsyncMock(
            return_value=MagicMock(values={"user_id": "guest-1"})
        )

        values = asyncio.run(_load_existing_state(graph, config))
        self.assertEqual(values["query"], "Plan a trip to Kyoto")
        self.assertEqual(values["flights"], "Train details")
        checkpointer.aget_tuple.assert_awaited_once()

        # A thread written after the rename never touches the raw blob.
        graph.aget_state = AsyncMock(
            return_value=MagicMock(values={"query": "Current trip", "user_id": "guest-1"})
        )
        values = asyncio.run(_load_existing_state(graph, config))
        self.assertEqual(values["query"], "Current trip")
        self.assertEqual(checkpointer.aget_tuple.await_count, 1)


if __name__ == "__main__":
    unittest.main()
