import {
  ParsedTripPlan,
  TravelSuccessResponse,
} from '../types';
import { formatTemperature } from './weather';

/**
 * Direct typed mapping from backend structured TripPlan payload into UI interfaces.
 * Zero regex matching or string scraping across the entire file.
 */
export function parseTripResponse(
  query: string,
  data: TravelSuccessResponse,
  baseQuery?: string
): ParsedTripPlan {
  // Direct typed structured payload from semantic backend (ZERO regex)
  if (data.plan) {
    return {
      destinationTitle: data.plan.destination_title,
      origin: data.plan.origin || data.plan.flights.origin,
      travelDates: data.plan.travel_dates,
      travelStartDate: data.plan.travel_start_date || undefined,
      travelEndDate: data.plan.travel_end_date || undefined,
      durationDays: data.plan.duration_days,
      durationLabel: data.plan.duration_label,
      currencyCode: data.plan.currency_code,
      estimatedBudget: data.plan.estimated_budget,
      budgetScope: data.plan.budget_scope,
      budgetBasis: data.plan.budget_basis,
      stayChoice: data.plan.stay_choice,
      budgetItems: (data.plan.budget_items || []).map((item) => ({
        category: item.category,
        label: item.label,
        amount: item.amount,
      })),
      overviewSummary: data.plan.overview_summary,
      flights: {
        origin: data.plan.flights.origin || data.plan.origin,
        destination: data.plan.flights.destination || data.plan.destination_title,
        routeType: data.plan.flights.route_type,
        primaryMode: data.plan.flights.primary_mode,
        modeSummary: data.plan.flights.mode_summary,
        modeRecommendation: data.plan.flights.mode_recommendation,
        departureAirport: data.plan.flights.departure_airport,
        arrivalAirport: data.plan.flights.arrival_airport,
        returnCity: data.plan.flights.return_city,
        originToAirportTransit: data.plan.flights.origin_to_airport_transit,
        airportToDestinationTransit: data.plan.flights.airport_to_destination_transit,
        duration: data.plan.flights.duration,
        fareRange: data.plan.flights.fare_range,
        airlines: data.plan.flights.airlines,
        airports: data.plan.flights.airports,
        trainOption: data.plan.flights.train_option ? {
          mode: data.plan.flights.train_option.mode,
          duration: data.plan.flights.train_option.duration,
          fareRange: data.plan.flights.train_option.fare_range,
          operators: data.plan.flights.train_option.operators,
          terminals: data.plan.flights.train_option.terminals,
          details: data.plan.flights.train_option.details,
        } : undefined,
        roadOption: data.plan.flights.road_option ? {
          mode: data.plan.flights.road_option.mode,
          duration: data.plan.flights.road_option.duration,
          fareRange: data.plan.flights.road_option.fare_range,
          operators: data.plan.flights.road_option.operators,
          terminals: data.plan.flights.road_option.terminals,
          details: data.plan.flights.road_option.details,
        } : undefined,
        seasonTips: data.plan.flights.season_tips,
        source: data.plan.flights.source || undefined,
        rawText: data.flight_results || '',
      },
      hotels: (data.plan.hotels || []).map(h => ({
        name: h.name,
        tier: h.tier,
        city: h.city || undefined,
        nights: h.nights ?? undefined,
        priceRange: h.price_range,
        location: h.location,
        amenities: h.amenities,
        description: h.description,
        source: h.source || undefined,
      })),
      itineraryDays: (data.plan.itinerary_days || []).map(d => ({
        dayNumber: d.day_number,
        title: d.title,
        morning: d.morning,
        afternoon: d.afternoon,
        evening: d.evening,
        highlights: d.highlights,
      })),
      weather: {
        currentConditions: data.plan.weather.current_conditions,
        temperature: formatTemperature(data.plan.weather.temperature),
        forecastSummary: data.plan.weather.forecast_summary,
        packingList: data.plan.weather.packing_list,
        source: data.plan.weather.source,
        timeline: data.plan.weather.timeline,
      },
      recommendations: data.plan.recommendations || [],
      followupSuggestions: data.plan.followup_suggestions || data.followup_suggestions || [],
      essentials: {
        countryCode: data.plan.essentials?.country_code,
        phrases: (data.plan.essentials?.phrases || []).map((phrase) => ({
          local: phrase.local,
          english: phrase.english,
          pronunciation: phrase.pronunciation,
          usage: phrase.usage,
        })),
        etiquette: data.plan.essentials?.etiquette || [],
        souvenirs: (data.plan.essentials?.souvenirs || []).map((souvenir) => ({
          item: souvenir.item,
          whereToBuy: souvenir.where_to_buy,
          note: souvenir.note,
        })),
        cash: {
          currency: data.plan.essentials?.cash?.currency,
          dailyRange: data.plan.essentials?.cash?.daily_range,
          cardAcceptance: data.plan.essentials?.cash?.card_acceptance,
          notes: data.plan.essentials?.cash?.notes || [],
        },
        connectivity: {
          simAndEsim: data.plan.essentials?.connectivity?.sim_and_esim,
          plugsAndVoltage: data.plan.essentials?.connectivity?.plugs_and_voltage,
          transitCard: data.plan.essentials?.connectivity?.transit_card,
          usefulApps: data.plan.essentials?.connectivity?.useful_apps || [],
        },
        safety: data.plan.essentials?.safety || [],
        emergency: (data.plan.essentials?.emergency || []).map((contact) => ({
          label: contact.label,
          number: contact.number,
          note: contact.note,
          source: contact.source,
        })),
        emergencyNote: data.plan.essentials?.emergency_note,
        researchedOn: data.plan.essentials?.researched_on,
      },
    };
  }

  // Fallback structure if backend plan payload is missing (Zero regex)
  return {
    destinationTitle: data.destination || baseQuery || query || '',
    durationLabel: '',
    budgetItems: [],
    overviewSummary: data.answer || '',
    flights: { rawText: data.flight_results || '' },
    hotels: [],
    itineraryDays: [],
    weather: {
      packingList: [],
    },
    recommendations: [],
    followupSuggestions: data.followup_suggestions || [],
    essentials: {
      phrases: [],
      etiquette: [],
      souvenirs: [],
      cash: { notes: [] },
      connectivity: { usefulApps: [] },
      safety: [],
      emergency: [],
    },
  };
}
