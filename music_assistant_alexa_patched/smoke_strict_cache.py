"""Run inside the experimental image, using actual installed MA models."""
import json
from music_assistant_models.media_items import Track, ProviderMapping
from music_assistant_models.queue_item import QueueItem
from music_assistant_models.player_queue import PlayerQueue
from music_assistant.controllers.player_queues.state import PlayerQueueData

track = Track(item_id="test-track", provider="spotify_test", name="Test",
              provider_mappings={ProviderMapping(item_id="test-track",
                  provider_domain="spotify", provider_instance="spotify_test")})
item = QueueItem.from_media_item("room", track)
item.extra_attributes["alexa_required_provider_domain"]="spotify"
item.extra_attributes["alexa_required_provider_instance"]="spotify_test"
queue = PlayerQueue(queue_id="room", active=False, display_name="Room", available=True, items=1)
data = PlayerQueueData(queue=queue,items=[item],userid="test-user")
state = json.loads(json.dumps(data.to_cache()))
items = json.loads(json.dumps(data.items_to_cache()))
restored = PlayerQueueData.from_cache(state,items)
assert restored.userid == "test-user"
assert len(restored.items) == 1
assert restored.items[0].extra_attributes["alexa_required_provider_domain"] == "spotify"
assert restored.items[0].extra_attributes["alexa_required_provider_instance"] == "spotify_test"
assert restored.items[0].streamdetails is None
assert restored.items[0].media_item.item_id == "test-track"
print("Actual MA queue cache roundtrip: provider domain and instance preserved")
