# Shared RSiena 1.5.0 input and effect-key contract for the two native runners.
# Sourced into a fresh Rscript invocation after folder and waves are validated.
rd <- function(name) as.matrix(read.table(file.path(folder,name),header=FALSE))
behavior <- rd("behavior.tsv")
n <- nrow(behavior)
stopifnot(ncol(behavior)==waves,n %in% c(20L,40L),
          all(is.finite(behavior)),all(behavior %in% 1:5),
          min(behavior)==1,max(behavior)==5)
networks <- array(0,dim=c(n,n,waves))
for (m in seq_len(waves)) {
    matrix <- rd(sprintf("net-%d.tsv",m))
    stopifnot(identical(dim(matrix),c(n,n)),all(matrix %in% 0:1),
              all(diag(matrix)==0))
    networks[,,m] <- matrix
}
stopifnot(any(vapply(seq_len(waves),function(m)
    !isSymmetric(networks[,,m]),logical(1))))
net <- sienaDependent(networks,allowOnly=FALSE)
level <- sienaDependent(behavior,type="behavior",allowOnly=FALSE)
dat <- sienaDataCreate(net,level)
eff <- getEffects(dat)
eff <- includeEffects(eff,transTrip,name="net",verbose=FALSE)
eff <- includeEffects(eff,altX,egoX,simX,name="net",interaction1="level",verbose=FALSE)
eff <- includeEffects(eff,avSim,name="level",interaction1="net",verbose=FALSE)
# Canonical keys use dependent-variable names, not effect row positions.
keys <- function(e, free_required=TRUE) {
    stopifnot(all(e$type %in% c("rate","eval")),!any(e$test))
    if (free_required) stopifnot(!any(e$fix))
    result <- character(nrow(e))
    for (i in seq_len(nrow(e))) {
        if (e$basicRate[i]) {
            stopifnot(e$name[i] %in% c("net","level"),e$type[i]=="rate",
                      e$period[i] %in% seq_len(waves-1L))
            label <- if (e$name[i]=="net") "net" else "beh"
            result[i] <- sprintf("rate %s (p%d)",label,as.integer(e$period[i]))
        } else {
            stopifnot(e$type[i]=="eval")
            if (e$name[i]=="net") {
                stopifnot(e$shortName[i] %in% c("density","recip","transTrip","altX","egoX","simX"))
                if (e$shortName[i] %in% c("altX","egoX","simX"))
                    stopifnot(e$interaction1[i]=="level")
                result[i] <- e$shortName[i]
            } else {
                stopifnot(e$name[i]=="level",e$shortName[i] %in% c("linear","quad","avSim"))
                if (e$shortName[i]=="avSim") stopifnot(e$interaction1[i]=="net")
                result[i] <- paste("beh",e$shortName[i])
            }
        }
    }
    stopifnot(!anyDuplicated(result))
    result
}
requested <- read.delim(file.path(folder,"parameters.tsv"),check.names=FALSE,stringsAsFactors=FALSE)
stopifnot(identical(names(requested),c("key","theta")),!anyDuplicated(requested$key),
          all(is.finite(requested$theta)),nrow(requested)==2L*(waves-1L)+9L)
sel <- which(eff$include)
before <- keys(eff[sel,,drop=FALSE])
stopifnot(setequal(before,requested$key),length(before)==nrow(requested))
eff$initialValue[sel] <- requested$theta[match(before,requested$key)]
