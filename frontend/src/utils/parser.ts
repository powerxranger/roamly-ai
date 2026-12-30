import {
  ParsedTripPlan,
  TravelSuccessResponse,
} from '../types';
import { formatTemperature } from './weather';

/**
 * Direct typed mapping from backend structured TripPlan payload into UI interfaces.
 * Defensive against older or partially corrupt snapshots (missing sections/null
 * lists) so a shared link never blanks the whole app.
 */
export function parseTripResponse(
  query: string,
  data: TravelSuccessResponse,
  baseQuery?: string
): ParsedTripPlan {
  if (data.plan) {
    const plan = data.plan;
    const flights = plan.flights || {};
    const weather = plan.weather || {};
    const essentials = plan.essentials || null;
    const destinationTitle = plan.destination_title || data.destination || '';
    const packingList = Array.isArray(weather.packing_list) ? weather.packing_list : [];

    return {
      destinationTitle,
      origin: plan.origin || flights.origin,
      travelDates: plan.travel_dates,
      travelStartDate: plan.travel_start_date || undefined,
      travelEndDate: plan.travel_end_date || undefined,
      durationDays: plan.duration_days,
      durationLabel: plan.duration_label || '',
      currencyCode: plan.currency_code,
      estimatedBudget: plan.estimated_budget,
      budgetScope: plan.budget_scope,
      budgetBasis: plan.budget_basis,
      budgetWarning: plan.budget_warning || undefined,
      travelerCount: plan.traveler_count ?? undefined,
      oneWay: Boolean(plan.one_way),
      stayChoice: plan.stay_choice,
      budgetItems: (Array.isArray(plan.budget_items) ? plan.budget_items : []).map((item) => ({
        category: item.category,
        label: item.label,
        amount: item.amount,
      })),
      budgetNotes: Array.isArray(plan.budget_notes) ? plan.budget_notes : [],
      overviewSummary: plan.overview_summary || '',
      flights: {
        origin: flights.origin || plan.origin,
        destination: flights.destination || destinationTitle,
        routeType: flights.route_type,
        primaryMode: flights.primary_mode,
        modeSummary: flights.mode_summary,
        modeRecommendation: flights.mode_recommendation,
        departureAirport: flights.departure_airport,
        arrivalAirport: flights.arrival_airport,
        returnCity: flights.return_city,
        originToAirportTransit: flights.origin_to_airport_transit,
        airportToDestinationTransit: flights.airport_to_destination_transit,
        duration: flights.duration,
        fareRange: flights.fare_range,
        airlines: Array.isArray(flights.airlines) ? flights.airlines : [],
        airports: Array.isArray(flights.airports) ? flights.airports : [],
        trainOption: flights.train_option ? {
          mode: flights.train_option.mode,
          duration: flights.train_option.duration,
          fareRange: flights.train_option.fare_range,
          operators: flights.train_option.operators,
          terminals: flights.train_option.terminals,
          details: flights.train_option.details,
        } : undefined,
        roadOption: flights.road_option ? {
          mode: flights.road_option.mode,
          duration: flights.road_option.duration,
          fareRange: flights.road_option.fare_range,
          operators: flights.road_option.operators,
          terminals: flights.road_option.terminals,
          details: flights.road_option.details,
        } : undefined,
        seasonTips: flights.season_tips,
        source: flights.source || undefined,
        rawText: data.flight_results || '',
      },
      hotels: (Array.isArray(plan.hotels) ? plan.hotels : []).map(h => ({
        name: h.name,
        tier: h.tier,
        city: h.city || undefined,
        nights: h.nights ?? undefined,
        priceRange: h.price_range,
        location: h.location,
        amenities: Array.isArray(h.amenities) ? h.amenities : [],
        description: h.description || '',
        source: h.source || undefined,
      })),
      itineraryDays: (Array.isArray(plan.itinerary_days) ? plan.itinerary_days : []).map(d => ({
        dayNumber: d.day_number,
        title: d.title,
        morning: d.morning,
        afternoon: d.afternoon,
        evening: d.evening,
        highlights: Array.isArray(d.highlights) ? d.highlights : [],
      })),
      weather: {
        currentConditions: weather.current_conditions,
        temperature: weather.temperature ? formatTemperature(weather.temperature) : undefined,
        forecastSummary: weather.forecast_summary,
        packingList,
        source: weather.source,
        timeline: weather.timeline,
      },
      recommendations: Array.isArray(plan.recommendations) ? plan.recommendations : [],
      followupSuggestions: (Array.isArray(plan.followup_suggestions)
        ? plan.followup_suggestions
        : data.followup_suggestions) || [],
      essentials: {
        countryCode: essentials?.country_code,
        phrases: (Array.isArray(essentials?.phrases) ? essentials?.phrases : []).map((phrase) => ({
          local: phrase.local,
          english: phrase.english,
          pronunciation: phrase.pronunciation,
          usage: phrase.usage,
        })),
        etiquette: Array.isArray(essentials?.etiquette) ? essentials.etiquette : [],
        souvenirs: (Array.isArray(essentials?.souvenirs) ? essentials.souvenirs : []).map((souvenir) => ({
          item: souvenir.item,
          whereToBuy: souvenir.where_to_buy,
          note: souvenir.note,
        })),
        cash: {
          currency: essentials?.cash?.currency,
          dailyRange: essentials?.cash?.daily_range,
          cardAcceptance: essentials?.cash?.card_acceptance,
          notes: Array.isArray(essentials?.cash?.notes) ? essentials.cash.notes : [],
        },
        connectivity: {
          simAndEsim: essentials?.connectivity?.sim_and_esim,
          plugsAndVoltage: essentials?.connectivity?.plugs_and_voltage,
          transitCard: essentials?.connectivity?.transit_card,
          usefulApps: Array.isArray(essentials?.connectivity?.useful_apps)
            ? essentials.connectivity.useful_apps
            : [],
        },
        safety: Array.isArray(essentials?.safety) ? essentials.safety : [],
        emergency: (Array.isArray(essentials?.emergency) ? essentials.emergency : []).map((contact) => ({
          label: contact.label,
          number: contact.number,
          note: contact.note,
          source: contact.source,
        })),
        emergencyNote: essentials?.emergency_note,
        researchedOn: essentials?.researched_on,
        source: essentials?.source || undefined,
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
