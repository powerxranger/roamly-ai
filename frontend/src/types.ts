export interface TravelRequest {
  message: string;
  thread_id?: string | null;
  stream?: boolean;
}

export interface TransitOptionPayload {
  mode: string;
  duration?: string;
  fare_range?: string;
  operators?: string[];
  terminals?: string[];
  details?: string;
}

export interface TourPhrasePayload {
  local: string;
  english: string;
  pronunciation?: string;
  usage?: string;
}

export interface SouvenirPayload {
  item: string;
  where_to_buy?: string;
  note?: string;
}

export interface CashGuidancePayload {
  currency?: string;
  daily_range?: string;
  card_acceptance?: string;
  notes?: string[];
}

export interface ConnectivityGuidancePayload {
  sim_and_esim?: string;
  plugs_and_voltage?: string;
  transit_card?: string;
  useful_apps?: string[];
}

export interface EmergencyContactPayload {
  label: string;
  number: string;
  note?: string;
  source?: string;
}

export interface EssentialsPayload {
  country_code?: string;
  phrases?: TourPhrasePayload[];
  etiquette?: string[];
  souvenirs?: SouvenirPayload[];
  cash?: CashGuidancePayload;
  connectivity?: ConnectivityGuidancePayload;
  safety?: string[];
  emergency?: EmergencyContactPayload[];
  emergency_note?: string;
  researched_on?: string;
  source?: string | null;
}

export interface BudgetItemPayload {
  category: string;
  label: string;
  amount: number;
}

export interface TravelPlanPayload {
  destination_title: string;
  origin?: string;
  travel_dates?: string;
  travel_start_date?: string | null;
  travel_end_date?: string | null;
  duration_days?: number;
  duration_label: string;
  currency_code?: string;
  estimated_budget?: string;
  budget_scope?: 'total' | 'per_person';
  budget_basis?: string;
  budget_warning?: string | null;
  traveler_count?: number | null;
  one_way?: boolean | null;
  stay_choice?: string;
  budget_items?: BudgetItemPayload[];
  budget_notes?: string[];
  overview_summary: string;
  flights: {
    origin?: string;
    destination?: string;
    route_type?: string;
    primary_mode?: string;
    mode_summary?: string;
    mode_recommendation?: string;
    departure_airport?: string;
    arrival_airport?: string;
    return_city?: string;
    origin_to_airport_transit?: string;
    airport_to_destination_transit?: string;
    duration?: string;
    fare_range?: string;
    airlines?: string[];
    airports?: string[];
    train_option?: TransitOptionPayload;
    road_option?: TransitOptionPayload;
    season_tips?: string;
    source?: string | null;
  };
  hotels: {
    name: string;
    tier: 'Luxury' | 'Boutique' | 'Value' | 'Recommended' | 'General';
    city?: string | null;
    nights?: number | null;
    price_range?: string;
    location?: string;
    amenities?: string[];
    description: string;
    source?: string | null;
  }[];
  itinerary_days: {
    day_number: number;
    title: string;
    morning?: string;
    afternoon?: string;
    evening?: string;
    highlights?: string[];
  }[];
  weather: {
    current_conditions?: string;
    temperature?: string;
    forecast_summary?: string;
    packing_list: string[];
    source?: string;
    timeline?: string;
  };
  recommendations: string[];
  followup_suggestions?: string[];
  essentials?: EssentialsPayload | null;
}

export type ImageKind =
  | 'destination'
  | 'landmark'
  | 'food'
  | 'market'
  | 'hotel'
  | 'none';

export type ImagePlacement = 'hero' | 'inline';

/** The single photo a message may render, chosen from its structured payload. */
export interface MessageImageAssignment {
  subject: string;
  kind: Exclude<ImageKind, 'none'>;
  placement: ImagePlacement;
}

export interface TravelUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cached_tokens?: number;
  llm_calls: number;
  model?: string;
  by_node?: Record<string, { prompt_tokens: number; completion_tokens: number }>;
}

export interface TravelSuccessResponse {
  success: true;
  thread_id: string;
  response_type?: 'plan' | 'conversation';
  query?: string;
  answer: string;
  plan?: TravelPlanPayload;
  destination?: string;
  flight_results: string;
  itinerary: string;
  followup_suggestions?: string[];
  image_query?: string | null;
  image_kind?: ImageKind | null;
  source?: string | null;
  llm_calls: number;
  usage?: TravelUsage;
}

/** A resolved destination photo plus the metadata needed to attribute it. */
export interface DestinationImage {
  url: string;
  alt: string;
  credit: string;
  creditUrl: string;
}

export type StreamEventType = 'start' | 'node_start' | 'node_complete' | 'complete' | 'error';

export interface StreamEvent {
  event: StreamEventType;
  thread_id?: string;
  node?: string;
  intent_type?: string;
  /**
   * Which scouts the router activated, sent with the router event.
   * They mirror the flags the backend agents read to decide whether to run.
   */
  needs_flights?: boolean;
  needs_hotels?: boolean;
  needs_weather?: boolean;
  needs_itinerary?: boolean;
  needs_essentials?: boolean;
  destination?: string;
  origin?: string;
  result?: TravelSuccessResponse;
  error?: string;
  status_code?: number;
  missing?: string[];
  retry_after?: number;
}

export interface HealthResponse {
  status: string;
  message: string;
  ready: boolean;
  storage?: {
    trips: string;
    checkpoints: string;
  };
  database?: {
    trips: boolean;
    checkpoints: boolean;
  };
  missing: string[];
}

export type PlannerTaskStatus = 'pending' | 'in_progress' | 'completed' | 'failed';

export interface PlannerTask {
  id: string;
  label: string;
  sublabel: string;
  icon: 'flight' | 'hotel' | 'weather' | 'essentials' | 'itinerary';
  status: PlannerTaskStatus;
}

/**
 * What the backend is doing with the current message, as classified by its
 * router. 'routing' is the neutral state before the router has answered.
 * Only 'planning' runs the research pipeline shown by the progress card.
 */
export type PlanningPhase = 'routing' | 'planning' | 'advising' | 'quick_reply';

export interface PlanningProgress {
  phase: PlanningPhase;
  /** Research steps of the planning pipeline. Empty for the other phases. */
  tasks: PlannerTask[];
}

export type ActiveTab = 'overview' | 'itinerary' | 'flights' | 'hotels' | 'weather' | 'essentials';

export interface ParsedTransitOption {
  mode: string;
  duration?: string;
  fareRange?: string;
  operators?: string[];
  terminals?: string[];
  details?: string;
}

// Parsed UI Data Structures
export interface ParsedFlightInfo {
  origin?: string;
  destination?: string;
  routeType?: string;
  primaryMode?: string;
  modeSummary?: string;
  modeRecommendation?: string;
  departureAirport?: string;
  arrivalAirport?: string;
  returnCity?: string;
  originToAirportTransit?: string;
  airportToDestinationTransit?: string;
  airports?: string[];
  airlines?: string[];
  duration?: string;
  fareRange?: string;
  trainOption?: ParsedTransitOption;
  roadOption?: ParsedTransitOption;
  seasonTips?: string;
  source?: string;
  rawText: string;
}

export interface ParsedHotelItem {
  name: string;
  tier: 'Luxury' | 'Boutique' | 'Value' | 'Recommended' | 'General';
  city?: string;
  nights?: number;
  priceRange?: string;
  location?: string;
  amenities?: string[];
  description: string;
  source?: string;
}

export interface ParsedItineraryDay {
  dayNumber: number;
  title: string;
  morning?: string;
  afternoon?: string;
  evening?: string;
  highlights?: string[];
}

export interface ParsedWeatherInfo {
  currentConditions?: string;
  temperature?: string;
  forecastSummary?: string;
  packingList: string[];
  source?: string;
  timeline?: string;
}

export interface ParsedTourPhrase {
  local: string;
  english: string;
  pronunciation?: string;
  usage?: string;
}

export interface ParsedSouvenir {
  item: string;
  whereToBuy?: string;
  note?: string;
}

export interface ParsedCashGuidance {
  currency?: string;
  dailyRange?: string;
  cardAcceptance?: string;
  notes: string[];
}

export interface ParsedConnectivity {
  simAndEsim?: string;
  plugsAndVoltage?: string;
  transitCard?: string;
  usefulApps: string[];
}

export interface ParsedEmergencyContact {
  label: string;
  number: string;
  note?: string;
  source?: string;
}

export interface ParsedEssentials {
  countryCode?: string;
  phrases: ParsedTourPhrase[];
  etiquette: string[];
  souvenirs: ParsedSouvenir[];
  cash: ParsedCashGuidance;
  connectivity: ParsedConnectivity;
  safety: string[];
  emergency: ParsedEmergencyContact[];
  emergencyNote?: string;
  researchedOn?: string;
  source?: string;
}

export interface ParsedBudgetItem {
  category: string;
  label: string;
  amount: number;
}

export interface ParsedTripPlan {
  destinationTitle: string;
  origin?: string;
  travelDates?: string;
  travelStartDate?: string;
  travelEndDate?: string;
  durationDays?: number;
  durationLabel: string;
  currencyCode?: string;
  estimatedBudget?: string;
  budgetScope?: 'total' | 'per_person';
  budgetBasis?: string;
  budgetWarning?: string;
  travelerCount?: number;
  oneWay?: boolean;
  stayChoice?: string;
  budgetItems: ParsedBudgetItem[];
  budgetNotes?: string[];
  overviewSummary: string;
  flights: ParsedFlightInfo;
  hotels: ParsedHotelItem[];
  itineraryDays: ParsedItineraryDay[];
  weather: ParsedWeatherInfo;
  recommendations: string[];
  followupSuggestions?: string[];
  essentials: ParsedEssentials;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  data?: TravelSuccessResponse;
  timestamp: Date;
}

export interface TripSummary {
  thread_id: string;
  title: string;
  destination: string;
  origin?: string | null;
  duration_label?: string | null;
  estimated_budget?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface StoredTurn {
  role: 'user' | 'assistant';
  content: string;
  ts?: string;
  response_type?: 'plan' | 'conversation';
  llm_calls?: number;
  plan?: TravelPlanPayload | null;
  image_query?: string | null;
  image_kind?: ImageKind | null;
  followup_suggestions?: string[];
  source?: string | null;
}

export interface TripRecord extends TripSummary {
  query?: string | null;
  answer?: string | null;
  llm_calls?: number;
  messages?: StoredTurn[];
  plan: TravelPlanPayload | null;
}

export interface SharedTrip {
  thread_id?: string;
  title: string;
  destination: string;
  origin?: string | null;
  duration_label?: string | null;
  estimated_budget?: string | null;
  query?: string | null;
  answer?: string | null;
  llm_calls?: number;
  plan: TravelPlanPayload;
  created_at: string;
  updated_at: string;
}

export interface SharedLinkSummary {
  token: string;
  destination: string;
  duration_label?: string | null;
  created_at?: string | null;
}


