package pe.fidelizacion.cobros

import androidx.room.ColumnInfo
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.RoomDatabase

@Entity(tableName = "pending_payment")
class PendingPayment(
    @PrimaryKey @ColumnInfo(name = "external_id") val externalId: String,
    val sealed: ByteArray,
    @ColumnInfo(name = "created_at") val createdAt: Long,
)

@Dao
interface PendingPayments {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    fun add(item: PendingPayment)

    @Query("SELECT * FROM pending_payment ORDER BY created_at LIMIT :limit")
    fun next(limit: Int): List<PendingPayment>

    @Query("DELETE FROM pending_payment WHERE external_id IN (:ids)")
    fun remove(ids: List<String>)

    @Query("SELECT count(*) FROM pending_payment")
    fun count(): Int
}

@Database(entities = [PendingPayment::class], version = 1, exportSchema = false)
abstract class QueueDatabase : RoomDatabase() {
    abstract fun payments(): PendingPayments
}
