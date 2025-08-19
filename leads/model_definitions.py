from django.db import models
import uuid
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from datetime import datetime, timedelta

# Alias timezone.now to now for convenience
now = timezone.now



from decimal import Decimal

def generate_batch_code(self):      
    """
    Generates a new batch code by incrementing the numeric suffix of the last batch.
    """
    last_batch = Inv_item_batches.objects.filter(inv_item=self.inv_item).order_by('batch_number').last()
    if last_batch and "-" in last_batch.batch_number:
        try:
            last_number = int(last_batch.batch_number.rsplit('-', 1)[-1])
        except ValueError:
            last_number = 0
        next_number = last_number + 1
    else:
        next_number = 1
    number_part = f"{next_number:05}"
    return f"{self.inv_item.item_code}-{number_part}"


class Inv_item_batches(models.Model):
    inv_item = models.ForeignKey(
        'Inv_Item', related_name='batches', on_delete=models.CASCADE
    )
    batch_number = models.CharField(max_length=50, null=False, blank=False)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    new_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=False)
    entry_date = models.DateField(auto_now_add=True)
    expiry_date = models.DateField(null=True, blank=True)
    prod_plan = models.ForeignKey(
        'Production_Plan', on_delete=models.CASCADE,
        null=True, blank=True
    )

    def __str__(self):
        return f"Batch {self.batch_number} ({self.quantity}) for {self.inv_item.item_name}"

    def save(self, *args, **kwargs):
        if not self.batch_number:
            self.batch_number = self.generate_batch_code()
        super().save(*args, **kwargs)
    
    class Meta:
        db_table = 'inv_item_batches'
        verbose_name = 'Inventory Item Batch'
        verbose_name_plural = 'Inventory Item Batches'
        ordering = ['batch_number']

    def __str__(self):
        return f"Batch {self.batch_number} ({self.quantity}) for {self.inv_item.item_name}"

    


class User(models.Model):
    id = models.BigAutoField(primary_key=True)
    username = models.CharField(max_length=150, unique=True, null=False, blank=False)
    email = models.EmailField(max_length=254, unique=True, null=False, blank=False)
    password = models.CharField(max_length=128, null=False, blank=False)

    class Meta:
        db_table = 'user'
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return self.username


class Inv_Stores(models.Model):
    """Model to store inventory store locations"""
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    store_name = models.CharField(max_length=255)
    store_code = models.CharField(max_length=50, unique=True, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    state = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    pin_code = models.CharField(max_length=20, blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'inv_stores'
        verbose_name = 'Inventory Store'
        verbose_name_plural = 'Inventory Stores'
        ordering = ['store_name']

    def __str__(self):
        return f"{self.store_name} ({self.store_code})" if self.store_code else self.store_name


class Jackbot(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=100, null=False, blank=False)
    version = models.CharField(max_length=50, null=True, blank=True)

    class Meta:
        db_table = 'jackbot'
        verbose_name = 'Jackbot'
        verbose_name_plural = 'Jackbots'

    def __str__(self):
        return f"{self.name} v{self.version}" if self.version else self.name


class Manufacturer(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)

    class Meta:
        db_table = 'manufacturer'
        verbose_name = 'Manufacturer'
        verbose_name_plural = 'Manufacturers'

    def __str__(self):
        return self.name


class Product_Category(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=254)
    
    class Meta:
        db_table = 'product_category'
        verbose_name = 'Product Category'
        verbose_name_plural = 'Product Categories'
    
    def __str__(self):
        return self.name


class Inventory_Category(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=254)

    class Meta:
        db_table = 'inventory_category'
        verbose_name = 'Inventory Category'
        verbose_name_plural = 'Inventory Categories'

    def __str__(self):
        return self.name


class Vendors(models.Model):
    vend_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vend_code = models.CharField(max_length=254, unique=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    inv_cat = models.ForeignKey(Inventory_Category, on_delete=models.CASCADE, null=True, blank=True)
    vend_comname = models.CharField(max_length=254)
    first_name = models.CharField(max_length=254)
    last_name = models.CharField(max_length=300)
    vend_phn = models.BigIntegerField()
    vend_email = models.EmailField(max_length=254, blank=True, null=True)
    address = models.TextField(max_length=5000, blank=True, null=True)
    city = models.CharField(max_length=254, blank=True, null=True)
    state = models.CharField(max_length=254, blank=True, null=True)
    country = models.CharField(max_length=254, blank=True, null=True)
    gstin = models.CharField(max_length=254, blank=True, null=True)
    lisc_no = models.CharField(max_length=254, blank=True, null=True)
    pin = models.BigIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    rating_choice = (
        ('High', 'High'),
        ('Medium', 'Medium'),
        ('Low', 'Low'),
    )
    rating_score = models.CharField(choices=rating_choice, max_length=25, null=True, blank=True)

    class Meta:
        db_table = 'vendors'
        verbose_name = 'Vendor'
        verbose_name_plural = 'Vendors'
        ordering = ['-created']

    def __str__(self):
        return self.vend_comname



class Products(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    category = models.ForeignKey(Product_Category, on_delete=models.SET_NULL, null=True, blank=True)
    vendor = models.ForeignKey(Vendors, on_delete=models.SET_NULL, null=True, blank=True)
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.SET_NULL, null=True, blank=True)
    prod_name = models.CharField(max_length=254, blank = False, null = False)
    created = models.DateTimeField(auto_now_add=True)
    modified = models.DateTimeField(auto_now=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=False, blank=False,default=0,verbose_name="Price")
    tax_rate = models.FloatField(null = False, blank = False)
    unitchoice = (
        ('Kg', 'Kg'),
        ('No', 'No'),
        ('Mtr', 'Mtr'),
        ('Ltr', 'Ltr'),
        ('Tonne', 'Tonne'),
        ('Metric Tonne', 'Metric Tonne'),
        ('Quintal', 'Quintal'),
        ('Nill', 'Nill'),
    )
    unit = models.CharField(choices=unitchoice, max_length=25, null=True, blank=True)
    description = models.TextField(blank=True, null=True, default='')
    prod_image = models.ImageField(upload_to='media/users/Post-Media', blank=True, null=True)
    prod_moq = models.DecimalField(max_digits=10, decimal_places=2, null=False, blank=False,default=0)

    class Meta:
        db_table = 'products'
        verbose_name = 'Product'
        verbose_name_plural = 'Products'
        ordering = ['-created']

    def __str__(self):
        return self.prod_name


class Leads(models.Model):
    lead_id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Primary key: a UUID to uniquely identify each lead."
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='leads',
        help_text="ForeignKey to the user that owns this lead."
    )
    first_name = models.CharField(
        max_length=254,
        blank=False,
        null=False,
        help_text="Lead's first name."
    )
    last_name = models.CharField(
        max_length=300,
        blank=False,
        null=False,
        help_text="Lead's last name."
    )
    company_name = models.CharField(
        max_length=300,
        blank=False,
        null=False,
        help_text="Name of the lead's company."
    )
    phn_num = models.BigIntegerField(
        blank=False,
        null=False,
        help_text="Lead's phone number."
    )
    lead_email = models.EmailField(
        max_length=254,
        blank=False,
        null=False,
        help_text="Lead's email address."
    )
    requirement = models.TextField(
        max_length=5000,
        blank=True,
        null=True,
        help_text="Detailed requirement or notes from the lead."
    )
    city = models.CharField(
        max_length=254,
        blank=True,
        null=True,
        help_text="Lead's city."
    )
    state = models.CharField(
        max_length=254,
        blank=True,
        null=True,
        help_text="Lead's state."
    )
    country = models.CharField(
        max_length=254,
        blank=True,
        null=True,
        help_text="Lead's country."
    )

    sourcechoice = [
        ('Direct', 'Direct'),
        ('Website', 'Website'),
        ('Social', 'Social'),
        ('Lead Platform', 'Lead Platform'),
        ('Reference', 'Reference'),
        ('Events & Exhibitions', 'Events & Exhibitions'),
    ]
    source = models.CharField(
        max_length=50,
        choices=sourcechoice,
        blank=False,
        null=False,
        help_text="Where the lead came from."
    )

    created = models.DateTimeField(
        auto_now_add=True,
        help_text="Timestamp when the lead was created."
    )
    bot = models.ForeignKey(
        Jackbot,
        on_delete=models.CASCADE,
        blank=True,
        null=True,
        related_name='leads',
        help_text="Which bot handled the lead (optional)."
    )

    class Meta:
        db_table = 'leads'
        verbose_name = 'Lead'
        verbose_name_plural = 'Leads'
        ordering = ['-created']

    def __str__(self):
        return f"{self.first_name} {self.last_name} - {self.company_name}"


class Cust_category(models.Model):
    """Category grouping for customers."""
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=254)

    class Meta:
        db_table = 'cust_category'
        verbose_name = 'Customer Category'
        verbose_name_plural = 'Customer Categories'

    def __str__(self):
        return self.name


class Customer(models.Model):
    """Customer master table."""
    cust_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cust_code = models.CharField(max_length=254, unique=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    category = models.ForeignKey(Cust_category, on_delete=models.CASCADE, null=True, blank=True)
    cust_comname = models.CharField(max_length=254)
    first_name = models.CharField(max_length=254)
    last_name = models.CharField(max_length=300)
    cust_phn = models.BigIntegerField()
    cust_email = models.EmailField(max_length=254, blank=True, null=True)
    address = models.TextField(max_length=5000, blank=True, null=True)
    city = models.CharField(max_length=254, blank=True, null=True)
    state = models.CharField(max_length=254, blank=True, null=True)
    country = models.CharField(max_length=254, blank=True, null=True)
    gstin = models.CharField(max_length=254, blank=True, null=True)
    lisc_no = models.CharField(max_length=254, blank=True, null=True)
    pin = models.BigIntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'customers'
        verbose_name = 'Customer'
        verbose_name_plural = 'Customers'
        ordering = ['-created']

    def __str__(self):
        return self.cust_comname


class Production_Employees(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    emp_code = models.CharField(max_length=254, unique=True, blank=True)
    emp_name = models.CharField(max_length=254)
    daily_working_hours = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'production_employees'

    def __str__(self):
        return f'{self.emp_name}'


class Machinery(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=False,
        blank=False
    )
    prod_cat = models.ForeignKey(
        Product_Category,
        on_delete=models.CASCADE,
        null=False,
        blank=False
    )
    asset_name = models.CharField(
        max_length=254,
        null=False,
        blank=False
    )
    daily_capacity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        null=False,
        blank=False
    )
    UNIT_CHOICES = [
        ('Kg', 'Kg'),
        ('Grams', 'Grams'),
        ('No', 'No'),
        ('Mtr', 'Mtr'),
        ('Ltr', 'Ltr'),
        ('Tonne', 'Tonne'),
        ('Metric Tonne', 'Metric Tonne'),
        ('Quintal', 'Quintal'),
        ('NA', 'NA'),
    ]
    unit = models.CharField(
        max_length=25,
        choices=UNIT_CHOICES,
        null=True,
        blank=True
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'machinery'
        verbose_name = 'Machinery'
        verbose_name_plural = 'Machinery Assets'
        ordering = ['-created']

    def __str__(self):
        return f"{self.asset_name}"


class Production_Plan(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=False,
        blank=False,
        help_text="The user who owns this production plan"
    )
    name = models.CharField(
        max_length=200,
        help_text="A human‑readable name for this plan"
    )
    start_date = models.DateField(
        help_text="When production is scheduled to begin"
    )
    end_date = models.DateField(
        help_text="When production is scheduled to finish"
    )
    created = models.DateTimeField(
        auto_now_add=True,
        help_text="When this plan record was created"
    )
    modified = models.DateTimeField(
        auto_now=True,
        help_text="When this plan record was last modified"
    )
    
    class Meta:
        db_table = 'production_plan'
        verbose_name = 'Production Plan'
        verbose_name_plural = 'Production Plans'
        ordering = ['-created']

    def __str__(self):
        return f"{self.name} ({self.start_date} → {self.end_date})"


class Inv_Item(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    inv_cat = models.ForeignKey(
        Inventory_Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    created = models.DateTimeField(auto_now_add=True)
    item_code = models.CharField(max_length=254, unique=True, blank=True)
    item_name = models.CharField(max_length=254)
    unitchoice = (
        ('Kg', 'Kg'), ('Grams', 'Grams'), ('No', 'No'),
        ('Mtr', 'Mtr'), ('Ltr', 'Ltr'), ('Tonne', 'Tonne'),
        ('Metric Tonne', 'Metric Tonne'), ('Quintal', 'Quintal'),
        ('Nill', 'Nill'),
    )
    unit = models.CharField(choices=unitchoice, max_length=25, null=True, blank=True)
    current_stock = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    min_stock     = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_stock     = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    buying_price  = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    packing_size  = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pack_unit     = models.CharField(choices=unitchoice, max_length=25, null=True, blank=True)
    pack_type_choice = (
        ('Carton','Carton'),('Bag','Bag'),('Roll','Roll'),
    )
    pack_type     = models.CharField(choices=pack_type_choice, max_length=25, null=True, blank=True)
    labelchoice = (
        ('High','High'),('Medium','Medium'),('Low','Low'),
    )
    label         = models.CharField(choices=labelchoice, max_length=25, null=True, blank=True)
    method_choice = (
        ('FIFO','FIFO'),('LIFO','LIFO'),
        ('WA','Weighted Average'),('FEFO','FEFO'),
    )
    method        = models.CharField(choices=method_choice, max_length=8, default='FIFO')
    pack_number   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    store = models.ForeignKey(
        Inv_Stores,
        on_delete=models.CASCADE,
        null=True,
        blank=True
    )
    standard_lead_time = models.BigIntegerField(default=0)
    tat_unitchoice = (
        ('Month','Months'),('Weeks','Weeks'),
        ('Days','Days'),('Minutes','Minutes'),
    )
    tat_choice    = models.CharField(choices=tat_unitchoice, max_length=20, default='Days')
    inv_cost      = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    average_monthly_consumption = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    out_of_stock_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    cost_of_carry = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    holding_period = models.BigIntegerField(default=0)
    wastage       = models.DecimalField(max_digits=10, decimal_places=2, default=0, null=True, blank=True)
    waste_cost    = models.DecimalField(max_digits=10, decimal_places=2, default=0, null=True, blank=True)
    updated       = models.DateTimeField(null=True, blank=True)
    item_type_choice = (
        ('Finished Goods','Finished Goods'),
        ('Semi-Finished Goods','Semi-Finished Goods'),
        ('Others','Others'),
    )
    item_type     = models.CharField(choices=item_type_choice, max_length=25, default='Others')
    prod_plan     = models.ForeignKey(
        Production_Plan,
        on_delete=models.CASCADE,
        null=True,
        blank=True
    )

    def __str__(self):
        return self.item_name

    def save(self, *args, **kwargs):
        # auto‑assign code
        if not self.item_code:
            self.item_code = self.generate_item_code()

        # pack_number & costs
        if self.unit == self.pack_unit and self.packing_size > 0:
            self.pack_number = self.current_stock / self.packing_size
        if self.current_stock > 0:
            self.inv_cost = self.current_stock * self.buying_price
        if self.wastage:
            self.waste_cost = self.wastage * self.buying_price

        # update holding_period
        if self.current_stock > 0 and not self.updated:
            self.updated = now()
            self.holding_period = 0
        elif self.current_stock == 0 and self.updated:
            self.holding_period = (now().date() - self.updated.date()).days

        super().save(*args, **kwargs)

        # avg monthly consumption - Stock_Usage model not implemented yet
    # six_months_ago = now() - timedelta(days=180)
    # usage = Stock_Usage.objects.filter(inv_item=self, date__gte=six_months_ago)
    # total = usage.aggregate(t=Sum('quantity'))['t'] or 0
    # self.average_monthly_consumption = total / 6
    # super().save(update_fields=('average_monthly_consumption',))
    pass

    def generate_item_code(self):
        prefix = "STOCK-"
        while True:
            number = ''.join(random.choices(string.digits, k=5))
            code = f"{prefix}{self.user.id}-{number}"
            if not Inv_Item.objects.filter(item_code=code).exists():
                return code
    
    class Meta:
        db_table = 'inv_item'
        verbose_name = 'Inventory Item'
        verbose_name_plural = 'Inventory Items'
        ordering = ['-created']

    def __str__(self):
        return f"{self.item_name}"


    




    



