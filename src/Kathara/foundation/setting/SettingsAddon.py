import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List


class SettingsAddon(ABC):
    # Settings that cannot be overwritten
    PROTECTED_SETTINGS: List[str] = []

    def load(self, settings: Dict[str, Any], check_protected: bool = False) -> None:
        for name, value in settings.items():
            if check_protected and name in self.PROTECTED_SETTINGS:
                logging.warning(f"Setting `{name}` is protected. Ignoring it.")
                continue

            if hasattr(self, name):
                setattr(self, name, value)

    def get(self, name: str) -> Any:
        if hasattr(self, name):
            return getattr(self, name)
        else:
            raise AttributeError

    def merge(self, settings: Dict[str, Any] = None) -> Dict[str, Any]:
        to_dict = self._to_dict()

        if settings:
            settings.update(to_dict)
            return settings

        return to_dict

    @abstractmethod
    def _to_dict(self) -> Dict[str, Any]:
        pass
