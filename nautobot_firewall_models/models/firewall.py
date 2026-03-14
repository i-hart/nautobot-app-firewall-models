# =============================================================================
# models.py - Add to nautobot_firewall_models/models/firewall.py
# =============================================================================

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
from nautobot.extras.models import ExternalIntegration

try:
    from nautobot.apps.models import PrimaryModel
    from nautobot.core.models.fields import NaturalOrderingField
except ImportError:
    from nautobot.extras.models import StatusModel as PrimaryModel
    from nautobot.utilities.ordering import NaturalOrderingField

try:
    from nautobot.apps.constants import CHARFIELD_MAX_LENGTH
except ImportError:
    CHARFIELD_MAX_LENGTH = 255


class ControlPlaneSystem(PrimaryModel):
    """Represents a firewall management system (e.g., Panorama, FMC)."""
    
    name = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        unique=True,
        help_text="Name of the control plane system"
    )
    
    _name = NaturalOrderingField(
        target_field="name",
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
        db_index=True,
    )
    
    management_type = models.CharField(
        max_length=50,
        choices=[
            ("panorama", "Palo Alto Panorama"),
            ("fmc", "Cisco Firepower Management Center"),
            ("tufin", "Tufin SecureTrack"),
            ("fortimanager", "Fortinet FortiManager"),
            ("checkpoint_mgmt", "Check Point Management Server"),
            ("nsx", "VMware NSX Manager"),
            ("other", "Other"),
        ],
        help_text="Type of firewall management system"
    )
    
    primary_ip = models.CharField(
        max_length=100,
        blank=True,
        help_text="Primary management IP or hostname"
    )
    
    api_endpoint = models.URLField(
        blank=True,
        help_text="API endpoint URL"
    )
    
    allow_deletes = models.BooleanField(default=False)

    version = models.CharField(
        max_length=50,
        blank=True,
        help_text="Software version"
    )
    
    description = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
    )
    
    external_integration = models.ForeignKey(
        to="extras.ExternalIntegration",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="control_plane_systems",
        help_text="External integration for API credentials"
    )
    
    location = models.ForeignKey(
        to="dcim.Location",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="control_plane_systems",
        help_text="Physical location"
    )
    
    class Meta:
        ordering = ["_name"]
        verbose_name = "Control Plane System"
        verbose_name_plural = "Control Plane Systems"
    
    def __str__(self):
        return self.name


class VirtualSystem(PrimaryModel):
    """Represents a virtual system (vsys) within a firewall."""
    
    name = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        help_text="Name of the virtual system"
    )
    
    _name = NaturalOrderingField(
        target_field="name",
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
        db_index=True,
    )
    
    control_plane = models.ForeignKey(
        to="nautobot_firewall_models.ControlPlaneSystem",
        on_delete=models.CASCADE,
        related_name="virtual_systems",
        help_text="Control plane managing this virtual system"
    )
    
    device = models.ForeignKey(
        to="dcim.Device",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="virtual_systems",
        help_text="Physical or virtual firewall device"
    )
    
    vsys_id = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(255)],
        help_text="Virtual system ID (1-255)"
    )
    
    description = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
    )
    
    max_sessions = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Maximum concurrent sessions"
    )
    
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this virtual system is active"
    )
    
    class Meta:
        ordering = ["control_plane___name", "_name"]
        verbose_name = "Virtual System"
        verbose_name_plural = "Virtual Systems"
        unique_together = [["control_plane", "name"]]
    
    def __str__(self):
        return f"{self.control_plane.name} - {self.name}"
    
    def clean(self):
        super().clean()
        if self.control_plane:
            existing = VirtualSystem.objects.filter(
                control_plane=self.control_plane,
                vsys_id=self.vsys_id
            ).exclude(pk=self.pk)
            if existing.exists():
                raise ValidationError({
                    'vsys_id': f'VSYS ID {self.vsys_id} already exists for {self.control_plane.name}'
                })


class LogicalGroup(PrimaryModel):
    """Represents a logical grouping (e.g., Panorama Device Group)."""
    
    name = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        unique=True,
        help_text="Name of the logical group",
    )
    
    _name = NaturalOrderingField(
        target_field="name",
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
        db_index=True,
    )
    
    control_plane = models.ForeignKey(
        to="nautobot_firewall_models.ControlPlaneSystem",
        on_delete=models.CASCADE,
        related_name="logical_groups",
        help_text="Control plane managing this logical group"
    )
    
    parent_group = models.ForeignKey(
        to="self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="child_groups",
        help_text="Parent logical group"
    )
    
    virtual_systems = models.ManyToManyField(
        to="nautobot_firewall_models.VirtualSystem",
        blank=True,
        related_name="logical_groups",
        help_text="Virtual systems in this group"
    )
    
    description = models.CharField(
        max_length=CHARFIELD_MAX_LENGTH,
        blank=True,
    )
    
    last_synced = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Last sync time"
    )
    
    metadata = models.JSONField(
        default=dict,
        blank=True,
        help_text="Additional metadata"
    )
    
    class Meta:
        ordering = ["control_plane___name", "_name"]
        verbose_name = "Logical Group"
        verbose_name_plural = "Logical Groups"
        unique_together = [["control_plane", "name"]]
    
    def __str__(self):
        return f"{self.control_plane.name} - {self.name}"
    
    def get_hierarchy_path(self):
        """Return the full hierarchy path."""
        path = [self.name]
        current = self.parent_group
        depth = 0
        while current and depth < 10:
            path.insert(0, current.name)
            current = current.parent_group
            depth += 1
        return " > ".join(path)
    
    def clean(self):
        super().clean()
        if self.parent_group:
            current = self.parent_group
            depth = 0
            while current and depth < 10:
                if current.pk == self.pk:
                    raise ValidationError({
                        'parent_group': 'Cannot create circular relationship'
                    })
                current = current.parent_group
                depth += 1
            if self.parent_group.control_plane != self.control_plane:
                raise ValidationError({
                    'parent_group': 'Parent must be from same control plane'
                })
