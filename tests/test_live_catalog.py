"""Regression: short-lived MA connections have no populated player/provider cache."""
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"app"))
from skill import ma_control

class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_authenticated_connection_explicitly_loads_live_catalog(self):
        client=NS(providers=[],players=NS(players=[]),send_command=AsyncMock(side_effect=[
            [{"domain":"alexa","instance_id":"alexa"},{"domain":"sendspin","instance_id":"sendspin"}],
            [{"player_id":"Bad","name":"Bad","provider":"alexa","type":"player"},
             {"player_id":"Studio","name":"Studio","provider":"alexa","type":"player"},
             {"player_id":"ugp_1","name":"Group","provider":"alexa","type":"player"},
             {"player_id":"group","name":"Group","provider":"alexa","type":"group"},
             {"player_id":"offline","name":"Offline","provider":"alexa","type":"player","available":False},
             {"player_id":"disabled","name":"Disabled","provider":"alexa","type":"player","enabled":False},
             {"player_id":"other","name":"Other","provider":"sendspin","type":"player"}]]))
        ctx=MagicMock()
        ctx.__aenter__.return_value=client
        with patch.object(ma_control,"MusicAssistantClient",return_value=ctx):
            result=await ma_control._physical_alexa_catalog("http://ma","token")
        self.assertEqual(result,{"Bad":"Bad","Studio":"Studio"})
        self.assertEqual([x.args[0] for x in client.send_command.await_args_list],["providers","players/all"])

    async def test_invalid_catalog_is_not_empty_success(self):
        client=NS(send_command=AsyncMock(side_effect=[[],None]))
        ctx=MagicMock()
        ctx.__aenter__.return_value=client
        with patch.object(ma_control,"MusicAssistantClient",return_value=ctx):
            with self.assertRaises(ValueError):
                await ma_control._physical_alexa_catalog("http://ma","token")
