"""Les mots de la carte dans la langue de l'installation (ADR 0381) : les sortes de lieux, les cuisines, les lignes d'une
fiche.

Ils s'écrivent en français dans leurs modules (``places.KIND_FR``, ``tags.CUISINE_FR``…) et leur anglais est ici, à
part du catalogue : un mot seul y voudrait dire autre chose ailleurs (« Source », « Glacier »). Ce qu'un fichier garde
déjà en français (la sorte d'une fiche DATAtourisme, le nom d'un contact) se dit en anglais à la lecture : changer
de langue ne demande pas de refaire la carte."""

from __future__ import annotations

from collections.abc import Mapping

from mika.kernel.language import english

#: les sortes d'OpenStreetMap (``places.KIND_FR``)
KIND = {
    "restaurant": "Restaurant", "cafe": "Café", "fast_food": "Fast food", "bar": "Bar", "pub": "Pub",
    "biergarten": "Beer garden", "ice_cream": "Ice-cream parlour", "food_court": "Food court",
    "hotel": "Hotel", "motel": "Motel", "guest_house": "Guest house", "hostel": "Hostel",
    "chalet": "Chalet", "apartment": "Holiday let", "camp_site": "Campsite",
    "caravan_site": "Motorhome stopover", "alpine_hut": "Mountain hut", "wilderness_hut": "Hut",
    "attraction": "Attraction", "viewpoint": "Viewpoint", "museum": "Museum", "gallery": "Gallery",
    "castle": "Castle", "manor": "Manor house", "ruins": "Ruins", "archaeological_site": "Archaeological site",
    "monument": "Monument", "memorial": "Memorial", "artwork": "Artwork", "fort": "Fort",
    "city_gate": "City gate", "lighthouse": "Lighthouse", "place_of_worship": "Place of worship",
    "theme_park": "Theme park", "zoo": "Zoo", "aquarium": "Aquarium", "fountain": "Fountain",
    "lavoir": "Wash house",
    "peak": "Peak", "saddle": "Mountain pass", "volcano": "Volcano", "cave_entrance": "Cave", "spring": "Spring",
    "waterfall": "Waterfall", "beach": "Beach", "bay": "Bay", "cape": "Cape", "glacier": "Glacier",
    "nature_reserve": "Nature reserve", "national_park": "National park", "park": "Park", "garden": "Garden",
    "forest": "Forest", "wood": "Wood", "water": "Lake or pond", "picnic_site": "Picnic area",
    "fuel": "Petrol station", "charging_station": "Charging point", "parking": "Car park",
    "rest_area": "Rest area", "services": "Service area", "toilets": "Toilets",
    "drinking_water": "Drinking water", "shelter": "Shelter",
    "supermarket": "Supermarket", "convenience": "Convenience store", "marketplace": "Market", "bakery": "Bakery",
    "pastry": "Pastry shop", "butcher": "Butcher", "greengrocer": "Greengrocer", "deli": "Delicatessen",
    "cheese": "Cheese shop", "wine": "Wine shop", "beverages": "Drinks shop", "mall": "Shopping centre",
    "department_store": "Department store", "farm": "Farm shop", "seafood": "Fishmonger",
    "chocolate": "Chocolate shop", "confectionery": "Sweet shop",
    "pharmacy": "Pharmacy", "hospital": "Hospital", "clinic": "Clinic", "doctors": "Doctor",
    "dentist": "Dentist", "veterinary": "Vet",
    "cinema": "Cinema", "theatre": "Theatre", "arts_centre": "Arts centre", "nightclub": "Nightclub",
    "swimming_pool": "Swimming pool", "water_park": "Water park", "sports_centre": "Sports centre",
    "stadium": "Stadium", "golf_course": "Golf course", "horse_riding": "Horse riding", "library": "Library",
    "post_office": "Post office", "atm": "Cash machine", "bank": "Bank", "townhall": "Town hall",
    "police": "Police", "laundry": "Launderette", "car_rental": "Car hire",
    "bicycle_rental": "Bike hire", "station": "Railway station", "bus_station": "Bus station",
    "ferry_terminal": "Ferry terminal", "aerodrome": "Aerodrome", "airport": "Airport",
    "city": "City", "town": "Town", "village": "Village", "hamlet": "Hamlet", "suburb": "District",
    "neighbourhood": "Neighbourhood", "quarter": "District", "locality": "Locality",
}
#: les cuisines d'OpenStreetMap (``tags.CUISINE_FR``)
CUISINE = {
    "french": "French", "regional": "regional", "italian": "Italian", "pizza": "pizza", "burger": "burgers",
    "kebab": "kebabs", "sandwich": "sandwiches", "japanese": "Japanese", "sushi": "sushi", "chinese": "Chinese",
    "asian": "Asian", "vietnamese": "Vietnamese", "thai": "Thai", "indian": "Indian",
    "lebanese": "Lebanese", "moroccan": "Moroccan", "mediterranean": "Mediterranean", "greek": "Greek",
    "turkish": "Turkish", "spanish": "Spanish", "portuguese": "Portuguese", "mexican": "Mexican",
    "american": "American", "korean": "Korean", "african": "African", "belgian": "Belgian",
    "crepe": "crêpes", "galette": "galettes", "seafood": "seafood", "fish": "fish",
    "fish_and_chips": "fish and chips", "steak_house": "steakhouse", "grill": "grill", "barbecue": "barbecue",
    "chicken": "chicken", "tacos": "tacos", "bagel": "bagels", "breakfast": "breakfast", "brunch": "brunch",
    "coffee_shop": "coffee", "tea": "tea", "cake": "cakes", "ice_cream": "ice cream", "bubble_tea": "bubble tea",
    "vegetarian": "vegetarian", "vegan": "vegan", "international": "international", "fine_dining": "fine dining",
    "savoyard": "Savoyard", "alsatian": "Alsatian", "flemish": "Flemish", "basque": "Basque",
    "provencal": "Provençal", "lyonnaise": "Lyonnaise", "couscous": "couscous", "tapas": "tapas",
    "brasserie": "brasserie", "bistro": "bistro", "wine_bar": "wine bar", "beer": "beer", "friture": "chip shop",
    "fries": "chips", "hot_dog": "hot dogs", "noodle": "noodles", "ramen": "ramen", "dumpling": "dumplings",
    "poke": "poke", "salad": "salads", "soup": "soups", "donut": "doughnuts", "waffle": "waffles",
}
#: les libellés et les valeurs d'une fiche, et les sortes que l'index des données touristiques garde en français
#: (``datatourisme.PLACE_TYPES``)
SAID = {
    "Cuisine": "Cuisine", "Horaires": "Opening hours", "Adresse": "Address", "Téléphone": "Phone", "Site": "Website",
    "Courriel": "Email", "Terrasse": "Outdoor seating", "Végétarien": "Vegetarian", "Vegan": "Vegan",
    "Fauteuil roulant": "Wheelchair", "À emporter": "Takeaway", "Livraison": "Delivery", "Réservation": "Booking",
    "Internet": "Internet", "Classement": "Rating", "Altitude": "Altitude", "Enseigne": "Brand",
    "Exploitant": "Operator", "Description": "Description", "Courriel de réservation": "Booking email",
    "Réservation en ligne": "Online booking",
    "oui": "yes", "non": "no", "uniquement": "only", "quelques plats": "some dishes", "accessible": "accessible",
    "en partie": "partly", "non accessible": "not accessible", "possible": "possible", "obligatoire": "required",
    "conseillée": "recommended", "Wi-Fi": "Wi-Fi", "par câble": "wired", "un poste": "a terminal",
    "gratuit": "free",
    "Rue": "Street", "Lieu-dit": "Locality", "Commune": "Town",
    "Manger": "Eat", "Dormir": "Sleep", "À voir": "See", "En route": "On the way", "Courses": "Shopping",
    "Santé": "Health", "Sortir": "Go out", "Villes et lieux-dits": "Towns and localities",
    "Restaurant": "Restaurant", "Brasserie": "Brasserie", "Restauration rapide": "Fast food", "Bar": "Bar",
    "Café": "Café", "Hôtel-restaurant": "Hotel and restaurant", "Restauration": "Food and drink", "Hôtel": "Hotel",
    "Camping": "Campsite", "Chambre d'hôtes": "Guest house", "Meublé de tourisme": "Holiday let",
    "Auberge de jeunesse": "Hostel", "Village vacances": "Holiday village", "Hébergement": "Accommodation",
    "Musée": "Museum", "Château": "Castle", "Édifice religieux": "Religious building", "Église": "Church",
    "Site archéologique": "Archaeological site", "Bâtiment remarquable": "Notable building",
    "Parc animalier": "Wildlife park", "Aquarium": "Aquarium", "Parc d'attractions": "Theme park",
    "Centre d'interprétation": "Visitor centre", "Site culturel": "Cultural site", "Parc ou jardin": "Park or garden",
    "Site naturel": "Natural site", "Théâtre": "Theatre", "Cinéma": "Cinema",
    "Sports et loisirs": "Sport and leisure", "Commerce": "Shop", "Office de tourisme": "Tourist office",
    "Transport": "Transport", "Lieu touristique": "Tourist attraction", "Événement": "Event",
}


def worded(french: str) -> str:
    """Ce libellé ou cette valeur d'une fiche, dans la langue de l'installation ; telle quelle si on ne la connaît pas
    (le nom d'un label, une valeur écrite par quelqu'un)."""
    return SAID.get(french, french) if english() else french


def named(key: str, french: Mapping[str, str], in_english: Mapping[str, str]) -> str:
    """Le nom d'une clé d'OpenStreetMap ; une clé sans nom : ses mots à elle."""
    return (in_english if english() else french).get(key, key.replace("_", " "))
